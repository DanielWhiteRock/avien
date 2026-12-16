import pytest

from rag.domain.identifiers import extract_identifiers


def test_settings_and_flags_but_not_hosts_or_abbreviations() -> None:
    text = "Set max_connections, log.retention.ms or --plan. See docs.aiven.io e.g. this."
    assert extract_identifiers(text) == {"max_connections", "log.retention.ms", "--plan"}


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("MAX_CONNECTIONS", {"max_connections"}),
        ("compression.type", {"compression.type"}),
        ("kafka.auto_create", {"kafka.auto_create", "auto_create"}),
        ("avn service create --no-fail-if-exists", {"--no-fail-if-exists"}),
        ("a table\n-----  ------\nand one--two", set()),
        ("ca.pem and main.py and index.html", set()),
        ("version 3.11.2", set()),
        ("TopicAuthorizationFailedError: [Error 29]", {"topicauthorizationfailederror"}),
        ("OpenSearch, ClickHouse, GitHub and PostgreSQL", set()),
        ("", set()),
    ],
)
def test_extract(text: str, found: set[str]) -> None:
    assert extract_identifiers(text) == found
