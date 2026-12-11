"""The builder, as root, tells a guest's profile of their week through `atlas guest-week` run as
the profile's user, and reads from the profile's own database, read-only, what its user told
Esoteria and how they used Atlas (`ServerHands`); `profilectl guests` prints the guests' report."""

import importlib
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from types import ModuleType

import pytest

from atlas import paths
from atlas.gateway.accounts import Accounts
from atlas.store import guest_feedback
from atlas.store.db import connect
from atlas.store.guest_feedback import GuestUse
from infra.server import profiles

SERVER = Path(__file__).parents[2] / "infra" / "server"


@pytest.fixture
def sam(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Profile sam's home on the server, its database made by its own engine."""
    monkeypatch.setattr(paths, "PROFILE_HOMES", tmp_path / "profiles")
    home = profiles.Profile("sam").atlas_home
    home.mkdir(parents=True)
    monkeypatch.setenv("ATLAS_HOME", str(home))
    with closing(connect()):
        pass
    return home


def test_a_guests_week_is_set_by_the_atlas_command_as_the_profiles_user(
    sam: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[list[str]] = []

    def run(command: list[str], **_: object) -> None:
        ran.append(command)

    monkeypatch.setattr(subprocess, "run", run)

    profiles.ServerHands().mark_guest("sam", 1_800_000_000.0, None)
    profiles.ServerHands().mark_guest("sam", 1_800_000_000.0, 1_800_259_200.0)

    assert [command[-2:] for command in ran] == [
        ["guest-week", "1800000000.0"],
        ["--paid-at", "1800259200.0"],
    ]
    assert all(command[:3] == ["runuser", "-u", "atlas-sam"] for command in ran)


def test_what_the_user_said_and_how_they_used_atlas_are_read_without_writing(sam: Path) -> None:
    with closing(connect()) as database:
        guest_feedback.tell_us(database, "Love the Rolodex", now=5.0)
        database.commit()
    before = (sam / "atlas.db").stat().st_mtime_ns

    said = profiles.ServerHands().feedback("sam")
    use = profiles.ServerHands().guest_use("sam")

    assert [(each.kind, each.words) for each in said] == [("tell-us", "Love the Rolodex")]
    assert use == GuestUse(gmail=False, last_wrote_at=None)
    assert (sam / "atlas.db").stat().st_mtime_ns == before
    assert profiles.ServerHands().feedback("kim") == []


@pytest.fixture
def profilectl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    (tmp_path / "server-url").write_text("https://atlas.esoteria.ai\n")
    monkeypatch.setattr(paths, "GATEWAY_ACCOUNTS", tmp_path / "accounts.db")
    monkeypatch.setattr(paths, "SERVER_URL", tmp_path / "server-url")
    monkeypatch.setattr(sys, "path", [str(SERVER), *sys.path])
    module = importlib.import_module("profilectl")
    monkeypatch.setattr(module, "LOCK", tmp_path / "profilectl.lock")
    return module


def test_profilectl_guests_prints_each_guest(
    profilectl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    accounts = Accounts(tmp_path / "accounts.db")
    rowan = accounts.make_account("rowan@example.com").id
    dana = accounts.make_account("dana@acme.com").id
    accounts.invites.join(accounts.invites.of(rowan).code, dana)
    accounts.feedback.why_not(dana, "Too pricey")

    profilectl.main(["guests"])

    said = capsys.readouterr().out
    assert "dana@acme.com (invited by rowan@example.com)" in said
    assert "not installed" in said and "week not started" in said
    assert "week-ended: “Too pricey”" in said
