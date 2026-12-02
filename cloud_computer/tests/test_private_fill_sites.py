"""A private fill checks the page is on its site in every step, not once: a page that loaded
another site's document since (a username's blur sending it to a sign-on provider, say) gets
nothing typed, and each field not filled yet is refused `left_site`."""

import time

import pytest
from fastapi.testclient import TestClient

from cloud_computer import private_fill
from tests.test_private_fill import EMAIL, PASSWORD, fill, opened, title


def test_a_page_that_left_the_fills_site_since_it_was_checked_gets_nothing_typed(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    elsewhere = pages.replace("127.0.0.1", "localhost")
    opened(service, f"{elsewhere}/private-login.html")

    # The page in front was on the fill's site when the fill first looked, and has loaded another
    # site's document since.
    def first_look(url: str) -> str:
        return pages

    monkeypatch.setattr(private_fill, "page_origin", first_look)

    receipt = fill(
        service,
        pages,
        {"id": "username", "kind": "username", "target": {"selector": "#email"}, "value": EMAIL},
        {"id": "password", "kind": "password", "target": {"label": "Password"}, "value": PASSWORD},
    )

    assert [(each["id"], each["status"], each["reason"]) for each in receipt["fields"]] == [
        ("username", "refused", "left_site"),
        ("password", "refused", "left_site"),
    ]
    assert "moved to another site" in receipt["fields"][0]["detail"]
    assert title(service) == "Sign in to Acme"


def test_a_frame_of_another_site_that_takes_the_focus_gets_nothing_typed(
    service: TestClient, pages: str
) -> None:
    # A chat widget from another site takes the focus back the moment it loses it, in its own
    # process, so anything typed to "the focused field" would land in it.
    opened(service, f"{pages}/private-login-widget.html")
    deadline = time.monotonic() + 15
    while title(service) != "Sign in to Acme, chat open":
        assert time.monotonic() < deadline, "The chat widget didn't open."
        time.sleep(0.1)

    receipt = fill(
        service,
        pages,
        {"id": "password", "kind": "password", "target": {"label": "Password"}, "value": PASSWORD},
    )

    assert [(each["id"], each["status"]) for each in receipt["fields"]] == [("password", "filled")]
    assert title(service) == "password right, widget empty"
