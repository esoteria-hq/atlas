"""Each stuck card's fix does what it says, end to end (`.scratch/card-system/spec.md` decision 7):
Try again runs the stuck work again, carried past an action no one can tell went; Take over's
Hand back carries the stuck work on; once the rep connects the connector its Connect names, the
work carries on by itself; and a card with no run of its own follows its thing again."""

import json
import time
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.integrations.cloud_computer_config import save_cloud_computer
from atlas.store import jobs, stuck_cards, tasks
from atlas.store.db import connect, transaction
from atlas.store.stuck_fixes import HANDED_BACK, STILL_UNKNOWN
from tests.api.atlas_goals import make_open_item_check
from tests.api.google_accounts import connect_google
from tests.api.rpc import Json, Rpc
from tests.api.test_atlas_card_contract import one_off, refusals
from tests.api.test_routine_cards import wait_for_card
from tests.api.test_ws_hubspot_connections import MAYA, connect_hubspot
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, task_note
from tests.waits import HANG_GUARD, until


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


_STUCK: Json = {
    "title": "The pipeline review is stuck",
    "text": "Atlas couldn't finish the review.",
    "category": "answer",
    "reason": "Keeps the weekly review going.",
    "stuck_reason": "Atlas needs you for this one.",
}


def _need(fix: str, **more: str) -> Json:
    """A fix with its need line: a Connect's names the app it asks for (`store.stuck_needs`)."""
    connector = more.get("connector")
    named = {"hubspot": "HubSpot", "github": "GitHub"}.get(connector or "")
    said = {"stuck_reason": f"Connect {named} so Atlas can finish the review."} if named else {}
    return {"stuck_fix": fix, **more, **said}


def _stuck_run(rpc: Rpc, fake_openai: FakeOpenAI, fix: str, **more: str) -> Json:
    """An Open item's check that stopped stuck with `fix`, its card as execution.get reads it: a
    stuck card is Atlas's own work's, a routine the user set up shows as stuck on Routines."""
    routine = rpc.call(
        "routine.save",
        {
            "name": "Pipeline review",
            "instruction": "Review the pipeline",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]
    make_open_item_check(routine["id"])
    fake_openai.reply(ToolCall("PublishResultCard", {**_STUCK, **_need(fix, **more)}))
    fake_openai.reply("Stuck until you help.")
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    card = wait_for_card(rpc, task_id, "waiting")
    assert card["stuck_fix"] == fix
    assert card["task"]["wait_reason"] == "blocked"
    return card


def _looks_at_the_connection(body: Json) -> bool:
    return "What changed: connection.ready" in str(body.get("input"))


def _hubspot_connected(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hubspot: FakeHubSpot
) -> None:
    """Maya connects HubSpot, once Atlas's own look at the new connection (a Wake-up of its own,
    calling the model too) is over, which takes none of the replies scripted for the test's work
    and leaves that work's request the last one sent."""
    fake_openai.reply("Nothing to tell about the new connection.", when=_looks_at_the_connection)
    connect_hubspot(rpc, browser, fake_hubspot, MAYA)
    until(
        lambda: (
            any(_looks_at_the_connection(body) for body in fake_openai.requests)
            and not any(
                task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
            )
        )
    )


def _said_to_the_model(fake_openai: FakeOpenAI, words: str) -> bool:
    return any(words in str(request["input"]) for request in fake_openai.requests)


def test_hand_back_after_take_over_carries_the_stuck_work_on(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    save_cloud_computer("http://computer:8790", "test-only-computer-key")
    card = _stuck_run(rpc, fake_openai, "take_over")
    session = card["task"]["session_id"]
    fake_openai.reply("Finished the review now that you signed in.")
    rpc.call("screen.take_over", {"session_id": session})
    rpc.call("screen.hand_back", {"session_id": session, "continue_session": True})
    done = wait_for_card(rpc, card["id"], "completed")
    assert done["stuck_reason"] is None
    assert _said_to_the_model(fake_openai, HANDED_BACK)


def test_connecting_the_connector_a_stuck_card_names_carries_its_work_on_by_itself(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hubspot: FakeHubSpot
) -> None:
    card = _stuck_run(rpc, fake_openai, "connect", connector="hubspot")
    assert card["stuck_connector"] == "hubspot"
    fake_openai.reply("Read the deals in HubSpot and finished the review.")
    _hubspot_connected(rpc, browser, fake_openai, fake_hubspot)
    done = wait_for_card(rpc, card["id"], "completed")
    assert done["stuck_reason"] is None
    assert _said_to_the_model(fake_openai, "I connected HubSpot: carry on.")


def test_try_again_carries_work_on_past_a_send_no_one_can_tell_went_and_never_resends(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def breaks(*_args: object) -> None:
        raise RuntimeError("a bug in Atlas")

    monkeypatch.setattr("atlas.approvals.approvals.execute", breaks)
    mailbox = "rep@acme.com"
    fake_openai.reply(
        ToolCall(
            "email_send",
            {"account": mailbox, "to": ["priya@acme.com"], "subject": "Pricing", "body": "Hi."},
            call_id="send",
        )
    )
    fake_openai.reply("Prepared the follow-up for review.")
    connect_google(rpc, browser, fake_google, mailbox)
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("execution.list")["cards"]) or not cards[0]["reviews"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    [draft] = rpc.call("approval.list")["cards"]
    rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "approve"})
    owner = cards[0]["id"]
    deadline = time.monotonic() + HANG_GUARD
    while not rpc.call("execution.get", {"task_id": owner})["card"]["stuck_reason"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    fake_openai.reply("Atlas can't tell whether the follow-up went: check your Sent folder.")
    assert rpc.call("task.continue", {"task_id": owner})["accepted"] is True
    done = wait_for_card(rpc, owner, "completed")
    assert done["stuck_reason"] is None
    [review] = done["reviews"]
    assert review["status"] == "unknown"
    assert _said_to_the_model(fake_openai, STILL_UNKNOWN.split(". ")[1].split(",")[0])
    assert fake_google.sent(mailbox) == []


def test_try_again_on_a_failing_jobs_card_runs_the_job_on_the_next_look(
    rpc: Rpc, clock: MovableClock
) -> None:
    now = clock.now.timestamp()
    with closing(connect()) as database:
        card = stuck_cards.raise_card(
            database,
            key="job:rolodex.read",
            title="Atlas can't keep reading your inbox",
            reason="Atlas has failed at reading your inbox for a day.",
            now=now,
        )
    assert rpc.call("execution.get", {"task_id": card})["card"]["stuck_fix"] == "try_again"
    assert rpc.call("task.continue", {"task_id": card})["accepted"] is True
    with closing(connect()) as database:
        assert jobs.find_job(database, "rolodex.read").next_run_at <= now
    assert rpc.call("execution.get", {"task_id": card})["card"]["stuck_reason"]


def test_stop_on_a_card_with_no_run_of_its_own_takes_it_off_until_its_thing_goes_well(
    rpc: Rpc, clock: MovableClock
) -> None:
    now = clock.now.timestamp()
    key, words = "job:rolodex.read", "Atlas has failed at reading your inbox for a day."

    def raised() -> str:
        with closing(connect()) as database:
            return stuck_cards.raise_card(
                database,
                key=key,
                title="Atlas can't keep reading your inbox",
                reason=words,
                now=now,
            )

    card = raised()
    assert rpc.call("task.stop", {"task_id": card})["accepted"] is True
    stopped = rpc.call("execution.get", {"task_id": card})["card"]
    assert (stopped["stuck_reason"], stopped["needs_you"]) == (None, False)
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []
    assert raised() == card
    assert rpc.call("execution.get", {"task_id": card})["card"]["stuck_reason"] is None
    with closing(connect()) as database:
        stuck_cards.withdraw(database, key)
    again = raised()
    assert again != card
    assert rpc.call("execution.get", {"task_id": again})["card"]["stuck_reason"] == words


def test_try_again_on_a_promise_card_from_before_the_pages_lets_it_go(
    rpc: Rpc, clock: MovableClock
) -> None:
    # Atlas no longer reads a promise's email itself (proactive Atlas reads it from the page's
    # source note), so a card it raised when it couldn't has nothing left to follow.
    now = clock.now.timestamp()
    with closing(connect()) as database:
        card = stuck_cards.raise_card(
            database,
            key="promise:k_1",
            title="A promise Atlas can't follow",
            reason="Atlas couldn't read the email behind the promise.",
            now=now,
        )
    assert rpc.call("task.continue", {"task_id": card})["accepted"] is True
    assert card not in [each["id"] for each in rpc.call("execution.list")["cards"]]


def test_try_again_on_an_open_items_card_runs_atlas_on_it(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    with closing(connect()) as database:
        card = stuck_cards.raise_card(
            database,
            key="open-item:o_1",
            title="An outcome past its deadline",
            reason="Atlas stopped checking on the Acme contract: its deadline passed.",
            now=clock.now.timestamp(),
        )
    fake_openai.reply("The Acme contract is still unsigned; Atlas keeps following it.")
    assert rpc.call("task.continue", {"task_id": card})["accepted"] is True
    done = wait_for_card(rpc, card, "completed")
    assert done["stuck_reason"] is None
    assert _said_to_the_model(fake_openai, "its deadline passed")


def test_connect_is_refused_for_an_app_already_connected_so_atlas_picks_try_again(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hubspot: FakeHubSpot
) -> None:
    _hubspot_connected(rpc, browser, fake_openai, fake_hubspot)
    fake_openai.reply(
        ToolCall("PublishResultCard", {**_STUCK, **_need("connect", connector="hubspot")})
    )
    card = _stuck_run(rpc, fake_openai, "try_again")
    [refused] = refusals(fake_openai)
    assert "HubSpot is already connected" in refused
    assert card["stuck_connector"] is None


def test_a_card_stuck_for_an_app_already_working_when_checked_carries_on(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hubspot: FakeHubSpot
) -> None:
    _hubspot_connected(rpc, browser, fake_openai, fake_hubspot)
    card = _stuck_run(rpc, fake_openai, "try_again")
    fake_openai.reply("Read the deals in HubSpot and finished the review.")
    with closing(connect()) as database, transaction(database):
        database.execute(
            "UPDATE stuck_cards SET fix='connect',connector='hubspot' WHERE task_id=?",
            (card["id"],),
        )
    done = wait_for_card(rpc, card["id"], "completed")
    assert done["stuck_reason"] is None
    assert _said_to_the_model(fake_openai, "I connected HubSpot: carry on.")


def test_connecting_keeps_the_card_stuck_and_says_why_when_its_work_cant_carry_on(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hubspot: FakeHubSpot
) -> None:
    card = _stuck_run(rpc, fake_openai, "connect", connector="hubspot")
    with closing(connect()) as database:
        helper = tasks.begin(
            database,
            session_id=card["task"]["session_id"],
            message_id=1,
            instruction="Read the HubSpot deals",
            trigger="event",
            toolset="proactive",
            owner="helper",
            now=time.time(),
            parent_id=card["id"],
        )
        with transaction(database):
            # Finished and already told to the card's work, so carrying that on is one run.
            database.execute(
                "UPDATE tasks SET status='completed',reported=1 WHERE id=?", (helper.id,)
            )
            database.execute(
                "UPDATE stuck_cards SET stuck_task_id=? WHERE task_id=?", (helper.id, card["id"])
            )
    _hubspot_connected(rpc, browser, fake_openai, fake_hubspot)
    deadline = time.monotonic() + HANG_GUARD
    while (seen := rpc.call("execution.get", {"task_id": card["id"]})["card"])[
        "stuck_fix"
    ] != "try_again":
        assert seen["stuck_reason"], seen
        assert time.monotonic() < deadline, seen
        time.sleep(0.02)
    assert "HubSpot is connected" in seen["stuck_reason"]
    # Connecting HubSpot also starts Atlas's own work on what it observes there, which must not
    # take the card's reply.
    fake_openai.reply(
        "Finished the review with HubSpot.",
        when=lambda body: f'"task_id": "{card["id"]}"' in task_note(body),
    )
    assert rpc.call("task.continue", {"task_id": card["id"]})["accepted"] is True
    assert wait_for_card(rpc, card["id"], "completed")["stuck_reason"] is None


def test_once_the_rep_stops_a_stuck_card_its_words_never_come_back_as_a_result(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    card = _stuck_run(rpc, fake_openai, "try_again")
    assert card["communication"] == "Atlas couldn't finish the review."
    rpc.call("task.stop", {"task_id": card["id"]})
    after = rpc.call("execution.get", {"task_id": card["id"]})["card"]
    assert (after["stuck_reason"], after["task"]["status"]) == (None, "stopped")
    # The words were the stuck card's; the rep acted on it, so nothing reads as a result.
    assert after["communication"] is None


def test_a_result_atlas_wrote_before_the_engine_got_its_card_stuck_stays_once_fixed(
    rpc: Rpc, clock: MovableClock
) -> None:
    now = clock.now.timestamp()
    with closing(connect()) as database:
        card = stuck_cards.raise_card(
            database,
            key="job:rolodex.read",
            title="Atlas can't keep reading your inbox",
            reason="Atlas has failed at reading your inbox for a day.",
            now=now,
        )
        with transaction(database):
            database.execute(
                "UPDATE execution_cards SET communication='Read 40 threads.' WHERE task_id=?",
                (card,),
            )
        stuck_cards.clear(database, [card])
    assert rpc.call("execution.get", {"task_id": card})["card"]["communication"] == (
        "Read 40 threads."
    )


def test_every_engine_made_stuck_card_takes_its_try_again(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Pipeline review",
            "instruction": "Review the pipeline",
            "trigger": one_off(clock),
        },
    )["routine"]
    # Atlas's own check: a routine the user set up that fails shows as stuck on Routines.
    make_open_item_check(routine["id"])
    fake_openai.fail(400, "invalid_request_error")
    failed = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    assert wait_for_card(rpc, failed, "failed")["stuck_fix"] == "try_again"
    fake_openai.reply("Reviewed the pipeline this time.")
    assert rpc.call("task.continue", {"task_id": failed})["accepted"] is True
    wait_for_card(rpc, failed, "completed")
    with closing(connect()) as database:
        database.execute("PRAGMA foreign_keys=OFF")
        cards = [
            stuck_cards.raise_card(
                database,
                key=key,
                title="Atlas can't follow this",
                reason="Atlas couldn't follow it for a day.",
                now=clock.now.timestamp(),
            )
            for key in ("job:rolodex.read", "offer:o_1", "promise:k_1", "open-item:o_1")
        ]
    fake_openai.reply("Followed the outcome again.")
    for card in cards:
        seen = rpc.call("execution.get", {"task_id": card})["card"]
        assert (seen["stuck_fix"], seen["origin"]["kind"]) == ("try_again", "follow")
        assert rpc.call("task.continue", {"task_id": card})["accepted"] is True, card


def test_stopping_its_routine_ends_a_stuck_card_as_a_result_no_fix_carries_on(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    card = _stuck_run(rpc, fake_openai, "try_again")
    rpc.call("routine.stop", {"routine_id": card["routine_id"]})
    after = rpc.call("execution.get", {"task_id": card["id"]})["card"]
    assert (after["stuck_reason"], after["stuck_fix"], after["needs_you"]) == (None, None, False)
    assert after["communication"].startswith(
        "This work ended before it finished. Its routine was stopped."
    )
    assert "What it got done: Atlas couldn't finish the review." in after["communication"]
    assert rpc.call("task.continue", {"task_id": card["id"]})["accepted"] is False
    with closing(connect()) as database:
        refused = stuck_cards.refusal(database, card["id"], "try_again", None, has_computer=False)
        assert refused is not None and "can't carry this work on" in refused
        assert tasks.continue_task(database, card["id"], now=time.time()) is False


def test_stopping_its_routine_ends_the_stuck_card_of_a_run_that_failed(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Pipeline review",
            "instruction": "Review the pipeline",
            "trigger": one_off(clock),
        },
    )["routine"]
    # Atlas's own check: a routine the user set up that fails shows as stuck on Routines.
    make_open_item_check(routine["id"])
    fake_openai.fail(400, "invalid_request_error")
    failed = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    assert wait_for_card(rpc, failed, "failed")["stuck_fix"] == "try_again"
    rpc.call("routine.stop", {"routine_id": routine["id"]})
    after = rpc.call("execution.get", {"task_id": failed})["card"]
    assert (after["stuck_reason"], after["needs_you"]) == (None, False)
    assert "ended before it finished" in after["communication"]
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []
    assert rpc.call("task.continue", {"task_id": failed})["accepted"] is False


def test_an_open_item_checks_run_stuck_for_a_connector_carries_on_once_it_is_connected(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hubspot: FakeHubSpot
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Pipeline review",
            "instruction": "Review the pipeline",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]
    make_open_item_check(routine["id"])
    fake_openai.reply(
        ToolCall("PublishResultCard", {**_STUCK, **_need("connect", connector="hubspot")})
    )
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    card = wait_for_card(rpc, task_id, "waiting")
    assert (card["origin"]["kind"], card["stuck_fix"]) == ("check", "connect")
    fake_openai.reply("Read the deals in HubSpot and finished the review.")
    _hubspot_connected(rpc, browser, fake_openai, fake_hubspot)
    done = wait_for_card(rpc, task_id, "completed")
    assert done["stuck_reason"] is None


def test_stopping_an_open_item_checks_stuck_run_holds_back_no_card_of_its_own(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Pipeline review",
            "instruction": "Review the pipeline",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]
    make_open_item_check(routine["id"])
    fake_openai.reply(ToolCall("PublishResultCard", {**_STUCK, "stuck_fix": "try_again"}))
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    wait_for_card(rpc, task_id, "waiting")
    rpc.call("task.stop", {"task_id": task_id})
    with closing(connect()) as database:
        assert database.execute("SELECT key FROM stopped_checks").fetchall() == []


def test_with_no_fix_that_would_help_the_work_goes_out_as_a_result_not_a_try_again(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # Live 2026-10-24: Connect for an app this Atlas can't connect was refused with "another fix
    # or none", then no fix was refused too, so a card went out stuck with a Try again that
    # nothing would change.
    routine = rpc.call(
        "routine.save",
        {
            "name": "Pipeline review",
            "instruction": "Review the pipeline",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                **_STUCK,
                "stuck_reason": "Connect Fireflies so Atlas can read the call's notes.",
                **_need("connect", connector="fireflies"),
            },
        )
    )
    fake_openai.reply(ToolCall("PublishResultCard", _STUCK))
    result = {key: value for key, value in _STUCK.items() if key != "stuck_reason"}
    fake_openai.reply(ToolCall("PublishResultCard", result))
    fake_openai.reply("Done.")
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    card = wait_for_card(rpc, task_id, "completed")
    said = [
        json.loads(part["output"]).get("error", "")
        for request in fake_openai.requests
        for part in request["input"]
        if part.get("type") == "function_call_output"
    ]
    unavailable, no_fix = [words for words in said if words][:2]
    for refused in (unavailable, no_fix):
        assert "as a result, with no stuck_reason" in refused
    assert "or none" not in unavailable
    assert card["stuck_fix"] is None
