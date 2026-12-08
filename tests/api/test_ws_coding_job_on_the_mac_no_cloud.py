"""A coding job on a Mac when the profile has no cloud computer (a Self-hosted Atlas, whose jobs run
on a Mac): a launch the Mac can't take, and a job the user's own coding agent couldn't do there,
offer only what the user has. Atlas's coding agent stands in for the user's own; the cloud
computer is never offered. A Codex or Claude Code not signed in there is told with how the user
signs it in. With a cloud computer, the same refusals offer it
(`test_ws_coding_job_on_the_mac`)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.fake_mac import mac_on_the_line
from tests.api.own_coding_agents import switch_on
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc
from tests.api.test_ws_coding_job_on_the_mac import (
    ON_THE_MAC,
    ask,
    ended,
    launched_always,
    reviewed,
)
from tests.api.test_ws_coding_jobs import output
from tests.fakes.fake_openai import FakeOpenAI, task_note

type Json = dict[str, Any]


@pytest.fixture(autouse=True)
def _repository_picked(picked: str) -> None:
    """acme/private picked for Atlas, and no cloud computer named."""


def _offers_the_cloud_computer(words: str) -> bool:
    return "cloud computer" in words or "cloud_computer" in words


def test_an_asleep_mac_offers_no_cloud_computer_when_there_is_none(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands"):
        pass
    ask(fake_openai, rpc, ON_THE_MAC, "Fix the login loop on my Mac", "Your Mac isn't reachable.")
    rpc.events_until_complete()

    refused = output(fake_openai, "launch")["error"]
    assert "asleep, or Atlas isn't running on it" in refused
    assert not _offers_the_cloud_computer(refused), refused


def test_never_allow_offers_no_cloud_computer_when_there_is_none(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "never"})
        ask(fake_openai, rpc, ON_THE_MAC, "Fix the login loop on my Mac", "It's set to Never.")
        rpc.events_until_complete()

        assert mac.asks_nothing_for(0.3), mac.strays
    refused = output(fake_openai, "launch")["error"]
    assert "Never allow" in refused
    assert not _offers_the_cloud_computer(refused), refused


def test_the_users_claude_code_missing_on_the_mac_offers_atlass_coding_agent_alone(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    switch_on()
    with mac_on_the_line(client, "mac_commands") as mac:
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        ask(
            fake_openai,
            rpc,
            {**ON_THE_MAC, "agent": "claude_code"},
            "Use my Claude Code on my Mac",
            "It isn't installed there.",
        )
        start = mac.next_ask()
        mac.refuse(start, "not_found", "Claude Code isn't installed on this Mac.")
        rpc.events_until_complete()

    refused = output(fake_openai, "launch")["error"]
    assert "Claude Code isn't installed on this Mac" in refused
    assert "Atlas's coding agent" in refused and "agent atlas" in refused
    assert not _offers_the_cloud_computer(refused), refused


def test_codex_not_signed_in_on_the_mac_is_told_with_how_to_sign_in_and_no_cloud_computer(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    switch_on()
    codex = {**ON_THE_MAC, "agent": "codex"}
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac, codex)
        fake_openai.reply("Codex isn't signed in on your Mac.")
        failed = {
            "job_id": job_id,
            "state": "failed",
            "folder": f"~/Atlas/coding-jobs/{job_id}",
            "error": "OpenAI refused Codex's sign-in: 401 Unauthorized",
            "trouble": "not_signed_in",
        }
        ended(mac, failed)
        rpc.events_until_complete(session_id=session)

    note = task_note(fake_openai.requests[-1])
    told = note[note.index("Codex isn't signed in") :].split("\n", 1)[0]
    assert "`codex login`" in told and "Atlas's coding agent" in told
    assert not _offers_the_cloud_computer(told), told


def test_a_launch_with_no_where_on_a_self_hosted_mac_waits_for_the_ask_card(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    launch = {k: v for k, v in ON_THE_MAC.items() if k != "where"}
    with mac_on_the_line(client, "mac_commands") as mac:
        ask(fake_openai, rpc, launch, "Fix the login loop", "It needs your yes.")
        rpc.events_until_complete()
        [card] = [c for c in rpc.call("approval.list")["cards"] if c["status"] == "pending"]
        assert card["account"] == "Rowan's MacBook Pro"
        assert reviewed(fake_openai) == []
        assert mac.asks_nothing_for(0.3), mac.strays


def test_a_mac_coding_artifact_reads_over_commands_when_files_is_off(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        _, job_id, _ = launched_always(client, rpc, fake_openai, mac, ON_THE_MAC)
        path = f"~/Atlas/coding-jobs/{job_id}/repo/atlas-artifacts/shot.png"
        reading = rpc.send("mac_file.read", {"path": path})
        asked = mac.next_ask()
        assert asked["method"] == "coding.artifact"
        mac.answer(
            asked,
            {
                "path": path,
                "size": 4,
                "data": "c2hvdA==",
                "end": True,
                "fingerprint": "a" * 64,
                "changed": 1_700_000_000.0,
            },
        )
        found = rpc.answer(reading)
    assert found["name"] == "shot.png" and found["data"] == "c2hvdA=="
