"""A coding job's Stop on the user's Mac: the chat's Stop is asked of the Mac once while it
takes its time, the card's Stop asks a quiet Mac again and owes the Stop until it answers and
reaches a Mac whose commands are switched off, a deleted chat's job is stopped once the Mac is
back; and a Stop that lands while the launch waits on the cloud computer ends the token it
minted and cancels a start that may have landed."""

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
        # The engine's passes run while the Mac hasn't answered: the Stop is already on its way.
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
        _, job_id, _ = launched_always(client, rpc, fake_openai, mac, claude)

        pressed = rpc.send("coding_job.stop", {"job_id": job_id})
        unanswered = [mac.next_ask() for _ in range(mac_coding_jobs.STOP_TRIES)]
        with pytest.raises(RpcError) as refused:
            rpc.answer(pressed)
        owed = mac.next_ask()
        mac.answer(owed, {**working(job_id), "state": "stopped"})

        assert [ask["method"] for ask in [*unanswered, owed]] == ["coding.stop"] * 4
        assert "Atlas stops it when that Mac answers" in refused.value.message
        assert "job-" not in refused.value.message
        # Landed once: no pass asks the Mac again; the Mac tells the job's end as any end.
        assert mac.asks_nothing_for(1.5), mac.strays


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

    # The Mac is away when the chat goes, and its job with the chat's rows.
    rpc.call("session.delete", {"session_id": session})

    with mac_on_the_line(client, "mac_commands") as mac:
        stop = mac.next_ask()
        assert (stop["method"], stop["params"]) == ("coding.stop", {"job_id": job_id})
        mac.answer(stop, {**working(job_id), "state": "stopped"})
        # Ended there once: no pass asks the Mac again.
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
    # The start may have landed: the job is cancelled there too, and its card shows it stopped.
    until_cancelled(fake_cloud_computer, start["job_id"])
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    assert (card["id"], card["state"]) == (start["job_id"], "stopped")
