"""The pages a browser opens without the token (a sign-in's return, an admin link, a share) tell
it to run nothing on them, frame them nowhere, read them as the HTML they are, keep no copy and
send no address on: each may show a one-time link or a file's name."""

import pytest
from fastapi.testclient import TestClient

from tests.api.page_styles import styled_only_by_its_own_style

_ANY = "0123456789abcdef0123456789abcdef"


@pytest.mark.parametrize(
    "path",
    [
        "/oauth/callback?state=bad&code=x",
        "/?state=bad&code=x",
        f"/connect/acme.{_ANY}{_ANY}",
        f"/shared/{_ANY}",
    ],
)
def test_a_page_opened_without_the_token_locks_down_the_browser(
    browser: TestClient, path: str
) -> None:
    page = browser.get(path)

    assert page.headers["content-type"].startswith("text/html"), page.status_code
    policy = page.headers.get("content-security-policy", "")
    assert "default-src 'none'" in policy and "frame-ancestors 'none'" in policy, policy
    assert styled_only_by_its_own_style(page.text, policy), policy
    assert page.headers.get("x-content-type-options") == "nosniff"
    assert page.headers.get("referrer-policy") == "no-referrer"
    assert page.headers.get("cache-control") == "no-store"
