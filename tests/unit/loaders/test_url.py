from collections.abc import Callable

import httpx
import pytest

from rag.domain.errors import (
    DocumentTooLarge,
    SourceNotReachable,
    TargetNotAllowed,
    UnsupportedMedia,
)
from rag.domain.ingest_types import IngestTarget
from rag.domain.types import MediaType, RawDocument
from rag.infrastructure.loaders.url import UrlLoader

PUBLIC = "93.184.215.14"
Handler = Callable[[httpx.Request], httpx.Response]


def page(body: str | bytes = "hi", kind: str = "text/plain", **headers: str) -> Handler:
    return lambda _: httpx.Response(200, content=body, headers={"content-type": kind} | headers)


def load(url: str, handler: Handler, resolve: dict[str, str] | None = None) -> RawDocument:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    addresses = resolve or {}
    loader = UrlLoader(client, lambda host: [addresses.get(host, PUBLIC)], max_bytes=100)
    batch = loader.open(IngestTarget(url=url))
    assert batch.uris == (url.split("#")[0],)
    return batch.load(batch.uris[0])


def test_connects_to_the_checked_address_but_names_the_host() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return page()(request)

    document = load("https://example.com:8443/a?b=c#part", handler)
    (request,) = seen
    assert str(request.url) == f"https://{PUBLIC}:8443/a?b=c"
    assert request.headers["host"] == "example.com:8443"
    assert request.extensions["sni_hostname"] == "example.com"
    assert document.uri == document.public_url == "https://example.com:8443/a?b=c"


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1", "10.0.0.5", "169.254.169.254", "::1", "192.168.1.4", "0.0.0.0",
        "100.64.0.1", "::ffff:127.0.0.1", "fd00::1", "224.0.0.1",
    ],
)  # fmt: skip
def test_private_addresses_are_refused(ip: str) -> None:
    with pytest.raises(TargetNotAllowed, match="private"):
        load("http://internal.example/", page(), {"internal.example": ip})


@pytest.mark.parametrize(
    "url", ["file:///etc/passwd", "ftp://example.com/a", "example.com", "http://"]
)
def test_only_web_addresses(url: str) -> None:
    with pytest.raises(TargetNotAllowed, match="http"):
        load(url, page())


def test_redirect_is_followed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/old":
            return httpx.Response(302, headers={"location": "/new"})
        return page("moved")(request)

    document = load("https://example.com/old", handler)
    assert (document.uri, document.data) == ("https://example.com/old", b"moved")


def test_redirect_to_a_private_address_is_refused() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://metadata.internal/key"})

    with pytest.raises(TargetNotAllowed, match="private"):
        load("https://example.com/", handler, {"metadata.internal": "169.254.169.254"})


def test_endless_redirects_stop() -> None:
    with pytest.raises(SourceNotReachable, match="redirect"):
        load("https://example.com/", lambda _: httpx.Response(302, headers={"location": "/"}))


def test_download_stops_at_the_limit() -> None:
    with pytest.raises(DocumentTooLarge):
        load("https://example.com/", page("x" * 101))


def test_error_status_and_network_errors_are_explained() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("slow", request=request)

    with pytest.raises(SourceNotReachable, match="404"):
        load("https://example.com/", lambda _: httpx.Response(404))
    with pytest.raises(SourceNotReachable, match=r"example\.com"):
        load("https://example.com/", down)


def test_unknown_host_is_explained() -> None:
    def resolve(_: str) -> list[str]:
        raise OSError("Name or service not known")

    loader = UrlLoader(httpx.Client(), resolve, max_bytes=100)
    with pytest.raises(SourceNotReachable, match=r"nowhere\.example"):
        loader.open(IngestTarget(url="https://nowhere.example/")).load("https://nowhere.example/")


def test_github_file_link_is_fetched_raw() -> None:
    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.headers["host"] + request.url.path)
        return page("# Hi")(request)

    document = load("https://github.com/o/r/blob/main/docs/a.md", handler)
    assert hosts == ["raw.githubusercontent.com/o/r/main/docs/a.md"]
    assert document.uri == "https://github.com/o/r/blob/main/docs/a.md"
    assert document.media_type is MediaType.MARKDOWN


@pytest.mark.parametrize("path", ["o/r", "o/r/", "o/r/tree/main/docs", "o/r.git"])
def test_github_repository_link_explains(path: str) -> None:
    with pytest.raises(UnsupportedMedia, match="inbox"):
        load(f"https://github.com/{path}", page())


def test_aiven_repository_is_already_loaded() -> None:
    with pytest.raises(UnsupportedMedia, match="already"):
        load("https://github.com/aiven/devportal", page())


@pytest.mark.parametrize(
    ("path", "content_type", "expected"),
    [
        ("a", "text/html; charset=utf-8", MediaType.HTML),
        ("a.md", "text/html", MediaType.HTML),
        ("a", "text/markdown", MediaType.MARKDOWN),
        ("a.md", "text/plain", MediaType.MARKDOWN),
        ("a.rst", "text/plain", MediaType.RST),
        ("a", "text/plain", MediaType.TEXT),
        ("a", "application/pdf", MediaType.PDF),
        ("a.pdf", "application/octet-stream", MediaType.PDF),
        ("a", "application/json", MediaType.TEXT),
        ("a.md", "", MediaType.MARKDOWN),
    ],
)
def test_type_comes_from_content_type_then_extension(
    path: str, content_type: str, expected: MediaType
) -> None:
    assert load(f"https://x.io/{path}", page(kind=content_type)).media_type is expected


def test_image_is_refused() -> None:
    with pytest.raises(UnsupportedMedia, match="image/png"):
        load("https://x.io/a", page(kind="image/png"))


def test_declared_charset_is_respected() -> None:
    document = load("https://x.io/a", page("Привет".encode("koi8-r"), "text/plain; charset=koi8-r"))
    assert document.data.decode() == "Привет"
