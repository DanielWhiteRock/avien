import pytest

from rag.infrastructure.parsers.decode import decode


@pytest.mark.parametrize(
    ("data", "text"),
    [
        ("naïve ®".encode(), "naïve ®"),
        (b"caf\xe9", "café"),
        (b"\xef\xbb\xbfa\r\nb", "a\nb"),
        ("héllo".encode("utf-16"), "héllo"),
        (b"a\rb", "a\nb"),
        (b"nul\x00byte", "nulbyte"),
        (b"\x81\x8d", "��"),
        (b"", ""),
    ],
)
def test_decode(data: bytes, text: str) -> None:
    assert decode(data) == text
