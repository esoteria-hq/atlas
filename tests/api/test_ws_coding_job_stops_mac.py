"""A coding job's Stop on the user's Mac."""

import pytest
from fastapi.testclient import TestClient

from atlas.api import mac_coding_jobs
from tests.api.coding_job_stop_cases import own_coding_agents_on as own_coding_agents_on
from tests.api.coding_job_stop_cases import until_cancelled
from tests.api.coding_job_stop_cases import vault_key as vault_key
from tests.api.fake_mac import mac_on_the_line
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_coding_job_on_the_mac import ON_THE_MAC, launched_always, working
from tests.api.test_ws_coding_jobs import LAUNCH, coding_agent, relay_status
from tests.api.test_ws_coding_jobs import named as named
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold


def test_the_chats_stop_is_asked_of_the_mac_once_while_the_mac_takes_its_time(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    claude = {**ON_THE_MAC, "agent": "claude_code"}
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac, claude)

        pressed = rpc.send("session.interrupt", {"session_id": session})
        stop = mac.next_ask()
        assert mac.asks_nothing_for(1.5), mac.strays
        mac.answer(stop, {**working(job_id), "state": "stopped"})
        rpc.answer(pressed)

        assert mac.asks_nothing_for(1.5), mac.strays
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    assert card["state"] == "stopped"


def test_the_cards_stop_asks_a_quiet_mac_again_and_owes_the_stop_until_it_answers(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mac_coding_jobs, "STOP_S", 0.3)
    claude = {**ON_THE_MAC, "agent": "claude_code"}
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac, claude)

        pressed = rpc.send("coding_job.stop", {"job_id": job_id})
        unanswered = [mac.next_ask() for _ in range(mac_coding_jobs.STOP_TRIES)]
        with pytest.raises(RpcError) as refused:
            rpc.answer(pressed)
        owed = mac.next_ask()
        mac.answer(owed, {**working(job_id), "state": "stopped"})

        assert [ask["method"] for ask in [*unanswered, owed]] == ["coding.stop"] * 4
        assert "Atlas stops it when that Mac answers" in refused.value.message
        assert "job-" not in refused.value.message
        assert mac.asks_nothing_for(1.5), mac.strays
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    assert card["state"] == "stopped"


def test_resuming_a_job_clears_a_stale_owed_mac_stop(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas.store import coding_jobs, owed_mac_coding_stops

    monkeypatch.setattr(mac_coding_jobs, "STOP_S", 0.3)
    claude = {**ON_THE_MAC, "agent": "claude_code"}
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac, claude)
    # Simulate an offline card Stop queuing an owed stop, then the job resuming on a follow-up.
    from atlas.store.db import open_database

    database = open_database()
    try:
        job = coding_jobs.find(database, job_id)
        assert job is not None
        owed_mac_coding_stops.owe(database, job_id)
        assert [row.job_id for row in owed_mac_coding_stops.due(database, now=0.0)] == [job_id]
        coding_jobs.followed_up(database, job_id, task_id=job.task_id, give_up_at=9e12)
        assert owed_mac_coding_stops.due(database, now=0.0) == []
    finally:
        database.close()


def test_the_cards_stop_reaches_a_mac_whose_commands_are_switched_off(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    claude = {**ON_THE_MAC, "agent": "claude_code"}
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac, claude)
        mac.switch()

        pressed = rpc.send("coding_job.stop", {"job_id": job_id})
        stop = mac.next_ask()
        mac.answer(stop, {**working(job_id), "state": "stopped"})
        rpc.answer(pressed)

        assert (stop["method"], stop["params"]) == ("coding.stop", {"job_id": job_id})
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    assert card["state"] == "stopped"


def test_a_deleted_chats_job_on_the_mac_is_stopped_there_once_the_mac_is_back(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    claude = {**ON_THE_MAC, "agent": "claude_code"}
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac, claude)

    rpc.call("session.delete", {"session_id": session})

    with mac_on_the_line(client, "mac_commands") as mac:
        stop = mac.next_ask()
        assert (stop["method"], stop["params"]) == ("coding.stop", {"job_id": job_id})
        mac.answer(stop, {**working(job_id), "state": "stopped"})
        assert mac.asks_nothing_for(1.5), mac.strays


def test_a_stop_while_the_launch_waits_ends_its_token_and_cancels_the_start(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    held = fake_cloud_computer.coding_start_hold = Hold()
    fake_openai.reply(coding_agent(LAUNCH))
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Fix the login loop in our repo"})
    held.wait_reached()
    [start] = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/start"]

    rpc.call("session.interrupt", {"session_id": session})
    held.release()

    assert relay_status(browser, start["model_relay"]["token"]) == 401
    until_cancelled(fake_cloud_computer, start["job_id"])
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    assert (card["id"], card["state"]) == (start["job_id"], "stopped")
