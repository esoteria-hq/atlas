"""LinkedIn at a person's pace: its pages open at least the pace apart, at most so many a day,
and only for chat runs. `localhost` stands in for LinkedIn's sites here; other pages, on
127.0.0.1, aren't slowed."""

import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.keys import hash_of
from tests.conftest import KEY

# Wide enough that two ordinary pages, even on a busy machine, open well inside it.
PACE = (2.0, 2.5)
DAILY_PAGES = 3


def linkedin_service(data_dir: Path) -> TestClient:
    app = create_app(
        data_dir=data_dir,
        key_hash=hash_of(KEY),
        headless=True,
        linkedin_hosts=("localhost",),
        linkedin_pace=PACE,
        linkedin_daily_pages=DAILY_PAGES,
    )
    return TestClient(app, headers={"Authorization": f"Bearer {KEY}"})


@pytest.fixture
def service(tmp_path: Path) -> Iterator[TestClient]:
    with linkedin_service(tmp_path) as client:
        yield client


def on_linkedin(pages: str, page: str) -> str:
    return pages.replace("127.0.0.1", "localhost") + page


def open_page(service: TestClient, url: str, trigger: str = "chat") -> int:
    asker = {"session_id": "s1", "trigger": trigger}
    return service.post("/browser/navigate", json={"url": url, **asker}).status_code


def test_linkedin_pages_open_at_least_the_pace_apart(service: TestClient, pages: str) -> None:
    assert open_page(service, f"{pages}/pricing.html") == 200
    # Pace applies between action admissions, including time the first page spends loading.
    started = time.monotonic()
    assert open_page(service, on_linkedin(pages, "/pricing.html")) == 200
    assert open_page(service, on_linkedin(pages, "/next.html")) == 200

    assert time.monotonic() - started >= PACE[0]


def test_other_sites_are_not_slowed(service: TestClient, pages: str) -> None:
    assert open_page(service, on_linkedin(pages, "/pricing.html")) == 200
    started = time.monotonic()

    assert open_page(service, f"{pages}/next.html") == 200
    assert open_page(service, f"{pages}/pricing.html") == 200

    assert time.monotonic() - started < PACE[0]


@pytest.mark.parametrize("trigger", ["job", "event", "compose"])
def test_linkedin_is_opened_only_for_chat_runs(
    service: TestClient, pages: str, trigger: str
) -> None:
    asker = {"session_id": "s2", "trigger": trigger}

    response = service.post(
        "/browser/navigate", json={"url": on_linkedin(pages, "/pricing.html"), **asker}
    )

    assert response.status_code == 403
    assert response.json() == {
        "error": "Atlas opens LinkedIn only when the rep asks for it in chat."
    }


def test_the_days_pages_stop_at_the_limit_and_stay_counted_after_a_restart(
    tmp_path: Path, pages: str
) -> None:
    with linkedin_service(tmp_path) as service:
        for _ in range(DAILY_PAGES):
            assert open_page(service, on_linkedin(pages, "/pricing.html")) == 200
        refused = service.post(
            "/browser/navigate",
            json={"url": on_linkedin(pages, "/next.html"), "session_id": "s1", "trigger": "chat"},
        )
    with linkedin_service(tmp_path) as restarted:
        still = open_page(restarted, on_linkedin(pages, "/next.html"))

    assert refused.status_code == 429
    assert refused.json() == {
        "error": f"Atlas has opened {DAILY_PAGES} LinkedIn pages today, as many as it opens in a "
        "day, so LinkedIn has no reason to restrict the rep's account. Ask again tomorrow."
    }
    assert still == 429
