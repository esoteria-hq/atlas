"""profilectl takes apart only a profile's own Linux user: the gateway's user is named like one
(atlas-gateway) and is neither made nor deleted as a profile."""

import pwd
from pathlib import Path
from typing import Any

import pytest

from atlas import paths
from infra.server import profiles


def _user(name: str, home: str) -> pwd.struct_passwd:
    return pwd.struct_passwd((name, "x", 990, 990, "", home, "/usr/sbin/nologin"))


@pytest.fixture
def ran(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    commands: list[tuple[str, ...]] = []
    users = {
        "atlas-gateway": _user("atlas-gateway", "/nonexistent"),
        "atlas-sam": _user("atlas-sam", str(tmp_path / "sam")),
    }

    def getpwnam(name: str) -> pwd.struct_passwd:
        return users[name]

    def read_registry() -> dict[str, Any]:
        return {"profiles": {}}

    def run(*command: str) -> None:
        commands.append(command)

    monkeypatch.setattr(paths, "PROFILE_HOMES", tmp_path)
    monkeypatch.setattr(profiles.pwd, "getpwnam", getpwnam)
    monkeypatch.setattr(profiles, "read_registry", read_registry)
    monkeypatch.setattr(profiles, "run", run)
    return commands


def test_deleting_the_gateway_by_its_user_name_is_refused(ran: list[tuple[str, ...]]) -> None:
    with pytest.raises(profiles.ProfileError, match="no profile named 'gateway'"):
        profiles.delete(profiles.Profile.named("gateway"), purge=True)

    assert ran == []


def test_making_a_profile_named_like_the_gateway_is_refused(ran: list[tuple[str, ...]]) -> None:
    with pytest.raises(profiles.ProfileError, match="profile gateway already exists"):
        profiles.make(profiles.Profile.named("gateway"))

    assert ran == []


def test_a_profile_whose_user_has_its_home_is_one(ran: list[tuple[str, ...]]) -> None:
    assert profiles.Profile.named("sam").has_user()
