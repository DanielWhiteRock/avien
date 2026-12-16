"""Web pages and files, without letting a link reach private networks."""

import codecs
import re
import socket
import time
from collections.abc import Callable
from ipaddress import IPv4Address, IPv6Address, ip_address
from urllib.parse import urldefrag

import httpx

from rag.domain.errors import (
    DocumentTooLarge,
    RagError,
    SourceNotReachable,
    TargetNotAllowed,
    UnsupportedMedia,
)
from rag.domain.ingest_types import IngestTarget
from rag.domain.types import MediaType, RawDocument, SourceKind
from rag.infrastructure.loaders.batch import Batch
from rag.infrastructure.loaders.media import SUPPORTED, from_content_type

_MAX_REDIRECTS = 5
_DEADLINE_SECONDS = 60
_HEADERS = {"user-agent": "rag-ingest/1.0", "accept": "text/html, text/*, application/pdf, */*"}
_GITHUB_FILE = re.compile(r"^/([^/]+)/([^/]+)/(?:blob|raw)/(.+)$")


def resolve_host(host: str) -> list[str]:
    return [str(info[4][0]) for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)]


def _is_public(address: str) -> bool:
    ip: IPv4Address | IPv6Address = ip_address(address.split("%")[0])
    if isinstance(ip, IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def _fetch_address(url: httpx.URL) -> httpx.URL:
    """GitHub shows files inside a web page; the raw address has the file itself."""
    if url.host not in {"github.com", "www.github.com"}:
        return url
    file = _GITHUB_FILE.match(url.path)
    if file:
        owner, repository, rest = file.groups()
        return httpx.URL(f"https://raw.githubusercontent.com/{owner}/{repository}/{rest}")
    if url.path.strip("/").removesuffix(".git").lower().startswith("aiven/devportal"):
        raise UnsupportedMedia(
            "The aiven/devportal repository is already in the index, in the collection "
            "aiven-docs. There is nothing to ingest."
        )
    raise UnsupportedMedia(
        "A GitHub repository or folder cannot be ingested by its link. Clone it into the inbox "
        "folder and ingest that path, or give the link of a single file."
    )


class UrlLoader:
    def __init__(
        self, client: httpx.Client, resolve: Callable[[str], list[str]], max_bytes: int
    ) -> None:
        self._client = client
        self._resolve = resolve
        self._max_bytes = max_bytes

    def supports(self, target: IngestTarget) -> bool:
        return target.url is not None

    def open(self, target: IngestTarget) -> Batch:
        url = urldefrag((target.url or "").strip()).url
        return Batch((url,), lambda uri: self._load(uri, target.collection))

    def _load(self, uri: str, collection: str) -> RawDocument:
        try:
            url = httpx.URL(uri)
            self._check_scheme(url)
            media_type, data = self._download(_fetch_address(url))
        except RagError:
            raise
        except (httpx.HTTPError, httpx.InvalidURL, OSError) as error:
            reason = str(error) or type(error).__name__
            raise SourceNotReachable(f"{uri} could not be fetched: {reason}") from error
        return RawDocument(
            uri=uri,
            kind=SourceKind.URL,
            media_type=media_type,
            data=data,
            collection=collection,
            public_url=uri,
        )

    def _check_scheme(self, url: httpx.URL) -> None:
        if url.scheme not in {"http", "https"} or not url.host:
            raise TargetNotAllowed(f"{url} is not a web address starting with http:// or https://.")

    def _checked_request(self, url: httpx.URL) -> httpx.Request:
        """A request to the very address that was checked.

        Looking the name up again when connecting would let a hostile name server answer
        with a private address the second time.
        """
        self._check_scheme(url)
        addresses = self._resolve(url.host)
        if not addresses or not all(_is_public(address) for address in addresses):
            raise TargetNotAllowed(f"{url.host} is on a private network, which is not allowed.")
        return self._client.build_request(
            "GET",
            url.copy_with(host=addresses[0]),
            headers=_HEADERS | {"host": url.netloc.decode("ascii")},
            extensions={"sni_hostname": url.raw_host.decode("ascii")},
        )

    def _download(self, url: httpx.URL) -> tuple[MediaType, bytes]:
        deadline = time.monotonic() + _DEADLINE_SECONDS
        for _ in range(_MAX_REDIRECTS + 1):
            response = self._client.send(
                self._checked_request(url), stream=True, follow_redirects=False
            )
            try:
                if response.is_redirect:
                    url = url.join(response.headers["location"])
                    continue
                if not response.is_success:
                    raise SourceNotReachable(f"{url} answered with {response.status_code}.")
                content_type = response.headers.get("content-type", "")
                media_type = from_content_type(content_type, url.path)
                if media_type is None:
                    raise UnsupportedMedia(
                        f"{url} is {content_type or 'of unknown type'}, which cannot be read. "
                        f"{SUPPORTED}"
                    )
                return media_type, self._to_utf8(self._read(response, url, deadline), response)
            finally:
                response.close()
        raise SourceNotReachable(f"{url}: more than {_MAX_REDIRECTS} redirects.")

    def _read(self, response: httpx.Response, url: httpx.URL, deadline: float) -> bytes:
        data = bytearray()
        for block in response.iter_bytes():
            data += block
            if len(data) > self._max_bytes:
                raise DocumentTooLarge(f"{url} is larger than {self._max_bytes:,} bytes.")
            if time.monotonic() > deadline:
                raise SourceNotReachable(f"{url} took longer than {_DEADLINE_SECONDS} seconds.")
        return bytes(data)

    def _to_utf8(self, data: bytes, response: httpx.Response) -> bytes:
        """Only a declared charset is converted; parsers detect the usual ones themselves."""
        try:
            charset = codecs.lookup(response.charset_encoding or "utf-8").name
        except LookupError:
            return data
        return data if charset == "utf-8" else data.decode(charset, errors="replace").encode()
