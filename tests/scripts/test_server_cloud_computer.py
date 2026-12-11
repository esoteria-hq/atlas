"""A profile made before its server had cloud computers is given one by profilectl, which also
reads a profile's cloud computer's challenge counts."""

from pathlib import Path
from typing import Any

import pytest

from infra.server import profiles

SAM = profiles.Profile("sam")


class Server:
    """What profilectl asked of the machine broker, the profile and systemd."""

    def __init__(self, broker_answer: dict[str, Any] | None) -> None:
        self.broker_answer = broker_answer
        self.asked: list[dict[str, Any]] = []
        self.as_profile: list[tuple[str, ...]] = []
        self.ran: list[tuple[str, ...]] = []


@pytest.fixture
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Server:
    made = Server({"address": "http://172.31.1.5:8790", "key": "the-key"})

    def read_registry() -> dict[str, Any]:
        return {"profiles": {"sam": {}}}

    def ask_broker(request: dict[str, Any]) -> dict[str, Any] | None:
        made.asked.append(request)
        return made.broker_answer

    def as_profile(_profile: profiles.Profile, *args: str, stdin: str | None = None) -> None:
        made.as_profile.append(args)

    def run(*command: str) -> None:
        made.ran.append(command)

    monkeypatch.setattr(profiles, "UNITS", tmp_path)
    monkeypatch.setattr(profiles, "read_registry", read_registry)
    monkeypatch.setattr(profiles, "ask_broker", ask_broker)
    monkeypatch.setattr(profiles, "as_profile", as_profile)
    monkeypatch.setattr(profiles, "run", run)
    return made


def test_a_profile_gets_its_machine_and_restarts_to_reach_it(server: Server) -> None:
    profiles.give_cloud_computer(SAM)

    assert server.asked == [{"op": "create", "profile": "sam"}]
    assert server.as_profile == [("cloud-computer", "set", "http://172.31.1.5:8790")]
    allowed = (SAM.unit_drop_ins / "cloud-computer.conf").read_text()
    assert "IPAddressAllow=172.31.1.5/32" in allowed
    assert server.ran[-1] == ("systemctl", "try-restart", *SAM.units)


def test_a_profile_with_a_machine_is_refused(server: Server) -> None:
    SAM.unit_drop_ins.mkdir()
    (SAM.unit_drop_ins / "cloud-computer.conf").write_text("[Service]\n")

    with pytest.raises(profiles.ProfileError, match="already has a cloud computer"):
        profiles.give_cloud_computer(SAM)
    assert server.asked == []


def test_a_server_without_cloud_computers_says_why_and_restarts_nothing(server: Server) -> None:
    server.broker_answer = {"not_set_up": True, "error": "no /etc/atlas/machines.json"}

    with pytest.raises(profiles.ProfileError, match="no /etc/atlas/machines.json"):
        profiles.give_cloud_computer(SAM)
    assert server.ran == []
    assert not (SAM.unit_drop_ins / "cloud-computer.pending").exists()


def test_an_unknown_profile_is_refused(server: Server) -> None:
    with pytest.raises(profiles.ProfileError, match="no profile lee"):
        profiles.give_cloud_computer(profiles.Profile("lee"))
    assert server.asked == []


def test_a_profiles_challenge_counts_are_read_as_its_user(server: Server) -> None:
    profiles.read_challenges(SAM)

    assert server.as_profile == [("cloud-computer", "challenges")]
    assert server.asked == []


def test_an_unknown_profiles_challenge_counts_are_refused(server: Server) -> None:
    with pytest.raises(profiles.ProfileError, match="no profile lee"):
        profiles.read_challenges(profiles.Profile("lee"))
    assert server.as_profile == []


def test_stop_disables_both_serve_and_worker_and_sleeps_cloud_computer_idempotently(
    server: Server,
) -> None:
    server.broker_answer = {"asleep": True}

    profiles.stop(SAM)
    profiles.stop(SAM)

    assert server.ran == [
        ("systemctl", "disable", "--now", "atlas-serve@sam.service", "atlas-worker@sam.service"),
        ("systemctl", "disable", "--now", "atlas-serve@sam.service", "atlas-worker@sam.service"),
    ]
    assert server.asked == [
        {"op": "sleep", "profile": "sam"},
        {"op": "sleep", "profile": "sam"},
    ]
