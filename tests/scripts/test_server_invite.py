"""`profilectl invite <email>`: an Account's invite link, its places left and its guests."""

import importlib
import sys
from pathlib import Path
from types import ModuleType

import pytest

from atlas import paths
from atlas.gateway.accounts import Accounts

SERVER = Path(__file__).parents[2] / "infra" / "server"


@pytest.fixture
def profilectl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """profilectl as root runs it, its store, lock and server address under `tmp_path`."""
    (tmp_path / "server-url").write_text("https://atlas.esoteria.ai\n")
    monkeypatch.setattr(paths, "GATEWAY_ACCOUNTS", tmp_path / "accounts.db")
    monkeypatch.setattr(paths, "SERVER_URL", tmp_path / "server-url")
    monkeypatch.setattr(sys, "path", [str(SERVER), *sys.path])
    module = importlib.import_module("profilectl")
    monkeypatch.setattr(module, "LOCK", tmp_path / "profilectl.lock")
    return module


def test_it_prints_the_accounts_link_and_its_places(
    profilectl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    accounts = Accounts(tmp_path / "accounts.db")
    rowan = accounts.make_account("rowan@example.com").id

    profilectl.main(["invite", "Rowan@Example.com"])

    code = accounts.invites.of(rowan).code
    assert capsys.readouterr().out.splitlines() == [
        f"https://atlas.esoteria.ai/invite/{code}",
        "10 of 10 places left.",
    ]


def test_places_can_be_set_and_guests_are_listed(
    profilectl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    accounts = Accounts(tmp_path / "accounts.db")
    rowan = accounts.make_account("rowan@example.com").id
    guest = accounts.make_account("dana@acme.com").id
    accounts.invites.join(accounts.invites.of(rowan).code, guest)

    profilectl.main(["invite", "rowan@example.com", "--places", "30"])

    said = capsys.readouterr().out.splitlines()
    assert said[1:] == [
        "29 of 30 places left.",
        "  dana@acme.com: joined, free week not started",
    ]


def test_a_guest_who_started_shows_the_days_they_earned(
    profilectl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    accounts = Accounts(tmp_path / "accounts.db", now=lambda: 1_798_000_000.0)
    rowan = accounts.make_account("rowan@example.com").id
    accounts.plans.give_free(rowan, 1_798_502_400.0)
    guest = accounts.make_account("dana@acme.com").id
    accounts.invites.join(accounts.invites.of(rowan).code, guest)
    accounts.invites.start(guest, most_users=6)
    started = accounts.invites.guest(guest)
    assert started is not None
    accounts.invites.add_free_days(started)

    profilectl.main(["invite", "rowan@example.com"])

    assert capsys.readouterr().out.splitlines()[2:] == [
        "  dana@acme.com: joined, free week started 2026-12-23, 3 days given (until 2027-01-01)",
    ]


def test_an_email_with_no_account_is_told_to_sign_in_first(profilectl: ModuleType) -> None:
    with pytest.raises(SystemExit, match="nobody@acme.com has no Account"):
        profilectl.main(["invite", "nobody@acme.com"])
