"""On the user's own computer, Atlas's Chrome gives back what it isn't using: a task's Chrome
closes once its run lets go of the browser, or after 10 idle minutes when a run never did, and its
caches go with it. Its profile stays, with the saved sign-ins, so the next web ask starts a Chrome
signed in where it was, on its last page. A page that waits on the user keeps its Chrome."""

import logging
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.contracts_base import task_digest
from cloud_computer.idle_closing import ON_THIS_COMPUTER
from cloud_computer.keys import hash_of
from cloud_computer.this_computer import ThisComputer
from tests.conftest import KEY, PRODUCTION_BUDGET, local_proxy
from tests.page_view import ref
from tests.test_idle_browsers_close import MINUTE, Checks, Machine, closed, task


@contextmanager
def on_this_computer(
    data_dir: Path, machine: Machine, checks: Checks, *, holder_quiet_after: float = 120.0
) -> Generator[TestClient]:
    """The service as `serve --this-computer` runs it, on the test's clock and idle checks; a
    run that stops asking lets go of its turn after `holder_quiet_after` real seconds."""
    app = create_app(
        data_dir=data_dir,
        key_hash=hash_of(KEY),
        this_computer=ThisComputer(),
        give_up_after=PRODUCTION_BUDGET,
        browser_proxy=local_proxy(),
        holder_quiet_after=holder_quiet_after,
        clock=lambda: machine.now,
        idle_closing=replace(
            ON_THIS_COMPUTER, memory_low=lambda: machine.low, between_checks=checks.between
        ),
    )
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as client:
        yield client


def profile(data_dir: Path, task_id: str) -> Path:
    return data_dir / "tasks" / task_digest(task_id) / "browser-profile"


def kept_in(folder: Path) -> list[str]:
    return sorted(each.name for each in folder.iterdir()) if folder.is_dir() else []


def page_says(service: TestClient, asker: dict[str, object], words: str) -> str:
    """The task's page once it says `words`, read again for a few seconds while it doesn't."""
    deadline = time.monotonic() + 10
    while True:
        snapshot = str(service.post("/browser/snapshot", json=asker).json()["snapshot"])
        if words in snapshot or time.monotonic() > deadline:
            return snapshot
        time.sleep(0.2)


@pytest.fixture
def machine() -> Machine:
    return Machine()


@pytest.fixture
def checks() -> Checks:
    return Checks()


def test_a_tasks_chrome_closes_with_its_run_and_the_next_ask_is_still_signed_in(
    data_dir: Path,
    pages: str,
    machine: Machine,
    checks: Checks,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="cloud_computer.browsers")
    done = task("done")
    with on_this_computer(data_dir, machine, checks) as service:
        signed_in = service.post(
            "/browser/navigate", json={**done, "url": f"{pages}/saved-sign-in.html?sign-in"}
        )
        assert "Cookie: signed in as Dana" in signed_in.json()["snapshot"]
        assert service.post("/browser/release", json=done).status_code == 200

        checks.run()

        assert closed(caplog) == ["done"]
        assert "Default" in kept_in(profile(data_dir, "done"))
        assert "Cache" not in kept_in(profile(data_dir, "done") / "Default")
        later = service.post(
            "/browser/navigate", json={**task("later"), "url": f"{pages}/saved-sign-in.html"}
        )
        assert "Cookie: signed in as Dana" in later.json()["snapshot"], later.text
        assert "Token: signed in as Dana" in later.json()["snapshot"], later.text
        again = service.post("/browser/snapshot", json=done)
        assert again.status_code == 200, again.text
        assert again.json()["url"] == f"{pages}/saved-sign-in.html?sign-in"


def test_a_chrome_whose_run_never_let_go_closes_after_10_idle_minutes(
    data_dir: Path,
    pages: str,
    machine: Machine,
    checks: Checks,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="cloud_computer.browsers")
    with on_this_computer(data_dir, machine, checks, holder_quiet_after=0) as service:
        opened = service.post(
            "/browser/navigate", json={**task("mid-run"), "url": f"{pages}/pricing.html"}
        )
        assert opened.status_code == 200, opened.text

        machine.now += 9 * MINUTE
        checks.run()
        assert closed(caplog) == []

        machine.now += 2 * MINUTE
        checks.run()
        assert closed(caplog) == ["mid-run"]


def test_a_page_waiting_on_the_users_yes_keeps_its_chrome_after_the_run(
    data_dir: Path,
    pages: str,
    machine: Machine,
    checks: Checks,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="cloud_computer.browsers")
    waiting = task("send-waiting")
    with on_this_computer(data_dir, machine, checks) as service:
        opened = service.post("/browser/navigate", json={**waiting, "url": f"{pages}/inmail.html"})
        send = ref(str(opened.json()["snapshot"]), "button", "Send")
        parked = service.post("/browser/park", json={**waiting, "ref": send})
        assert parked.status_code == 200, parked.text
        assert service.post("/browser/release", json=waiting).status_code == 200

        machine.now += 60 * MINUTE
        checks.run()

        assert closed(caplog) == []
        assert "Default" in kept_in(profile(data_dir, "send-waiting"))


def test_a_sign_in_a_site_keeps_in_indexeddb_outlasts_its_chromes_close(
    data_dir: Path,
    pages: str,
    machine: Machine,
    checks: Checks,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="cloud_computer.browsers")
    owner = task("indexeddb")
    with on_this_computer(data_dir, machine, checks) as service:
        signing_in = service.post(
            "/browser/navigate", json={**owner, "url": f"{pages}/indexeddb-sign-in.html?sign-in"}
        )
        assert signing_in.status_code == 200, signing_in.text
        assert "IndexedDB: signed in as Dana" in page_says(service, owner, "signed in as Dana")
        moved_on = service.post("/browser/navigate", json={**owner, "url": f"{pages}/pricing.html"})
        assert moved_on.status_code == 200, moved_on.text
        assert service.post("/browser/release", json=owner).status_code == 200

        checks.run()
        assert closed(caplog) == ["indexeddb"]

        again = service.post(
            "/browser/navigate", json={**owner, "url": f"{pages}/indexeddb-sign-in.html"}
        )
        assert again.status_code == 200, again.text
        assert "IndexedDB: signed in as Dana" in page_says(service, owner, "signed in as Dana")


def test_a_page_a_secure_form_waits_on_keeps_its_chrome_until_the_form_is_filled(
    data_dir: Path,
    pages: str,
    machine: Machine,
    checks: Checks,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="cloud_computer.browsers")
    signer = task("signer")
    code = {"id": "password", "kind": "password", "target": {"label": "Password"}}
    with on_this_computer(data_dir, machine, checks) as service:
        opened = service.post(
            "/browser/navigate", json={**signer, "url": f"{pages}/private-login.html"}
        )
        assert opened.status_code == 200, opened.text
        asked = service.post(
            "/browser/fill-private/preflight", json={**signer, "origin": pages, "fields": [code]}
        )
        assert asked.status_code == 200, asked.text
        assert service.post("/browser/release", json=signer).status_code == 200

        machine.now += 60 * MINUTE
        checks.run()
        assert closed(caplog) == []

        filled = service.post(
            "/browser/fill-private",
            json={
                **signer,
                "origin": pages,
                "fields": [{**code, "value": "correct-horse-battery-9"}],
            },
        )
        assert filled.status_code == 200, filled.text
        assert service.post("/browser/release", json=signer).status_code == 200
        checks.run()
        assert closed(caplog) == ["signer"]


def test_a_secure_form_left_unanswered_keeps_its_chrome_only_as_long_as_a_parked_page(
    data_dir: Path,
    pages: str,
    machine: Machine,
    checks: Checks,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="cloud_computer.browsers")
    signer = task("signer")
    code = {"id": "password", "kind": "password", "target": {"label": "Password"}}
    with on_this_computer(data_dir, machine, checks) as service:
        opened = service.post(
            "/browser/navigate", json={**signer, "url": f"{pages}/private-login.html"}
        )
        assert opened.status_code == 200, opened.text
        asked = service.post(
            "/browser/fill-private/preflight", json={**signer, "origin": pages, "fields": [code]}
        )
        assert asked.status_code == 200, asked.text
        assert service.post("/browser/release", json=signer).status_code == 200

        machine.now += 121 * MINUTE
        checks.run()
        assert closed(caplog) == ["signer"]


def test_the_tasks_next_run_lets_go_of_a_secure_forms_page(
    data_dir: Path,
    pages: str,
    machine: Machine,
    checks: Checks,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="cloud_computer.browsers")
    signer = task("signer")
    code = {"id": "password", "kind": "password", "target": {"label": "Password"}}
    with on_this_computer(data_dir, machine, checks) as service:
        opened = service.post(
            "/browser/navigate", json={**signer, "url": f"{pages}/private-login.html"}
        )
        assert opened.status_code == 200, opened.text
        asked = service.post(
            "/browser/fill-private/preflight", json={**signer, "origin": pages, "fields": [code]}
        )
        assert asked.status_code == 200, asked.text
        assert service.post("/browser/release", json=signer).status_code == 200

        carried_on = service.post(
            "/browser/navigate", json={**signer, "url": f"{pages}/pricing.html"}
        )
        assert carried_on.status_code == 200, carried_on.text
        assert service.post("/browser/release", json=signer).status_code == 200
        checks.run()

        assert closed(caplog) == ["signer"]
