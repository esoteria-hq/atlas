"""Origin normalization and parsing for private fill contracts."""

import pytest

from cloud_computer.contracts_private_fill import (
    FillTarget,
    PrivatePreflightRequest,
    PrivateTarget,
    origin_of,
    page_origin,
)


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("http://[::1]:8080", "http://[::1]:8080"),
        ("http://[::1]:80", "http://[::1]"),
        ("https://[::1]:443/", "https://[::1]"),
        ("http://[::1]", "http://[::1]"),
    ],
)
def test_origin_of_preserves_ipv6_brackets_and_round_trips(address: str, expected: str) -> None:
    normalized = origin_of(address)
    assert normalized == expected
    assert origin_of(normalized) == expected
    request = PrivatePreflightRequest(
        session_id="s1",
        trigger="chat",
        origin=normalized,
        fields=[PrivateTarget(id="user", kind="username", target=FillTarget(selector="#user"))],
    )
    assert request.origin == expected


@pytest.mark.parametrize(
    "address",
    [
        "https://:secret@example.com",
        "https://@example.com",
        "https://user:secret@example.com",
    ],
)
def test_origin_of_rejects_userinfo_including_password_only(address: str) -> None:
    assert origin_of(address) == ""
    assert page_origin(f"{address}/login") == ""


@pytest.mark.parametrize("url", ["http://[::1", "https://[bad", "about:blank"])
def test_page_origin_returns_empty_for_malformed_or_non_web_urls(url: str) -> None:
    assert page_origin(url) == ""


def test_page_origin_preserves_ipv6_brackets_for_page_url() -> None:
    assert page_origin("http://[::1]:8080/login?next=/home") == "http://[::1]:8080"
