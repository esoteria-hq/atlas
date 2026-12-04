"""Private outcomes keep exact source identities and one history across verified handoffs."""

import json
from datetime import timedelta
from typing import Any

import pytest

from tests.api.open_item_steps import perform
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD


def initial(goal: str, resource: str) -> dict[str, Any]:
    return {
        "action": "add",
        "goal_key": goal,
        # An item is known by its heading's words and its sources: each goal names its own.
        "text": f"Pricing sent; PO remains ({goal}).",
        "done_when": "Payment receipt is verified.",
        "next": "Check the PO.",
        "waiting_on": "them",
        "check_at": 1791648000,
        "source_refs": [
            {
                "source": "mail.thread",
                "connection_id": "acme-mail",
                "resource": resource,
                "quote": "Please send the PO.",
            }
        ],
        "evidence": "Rep asked to track this payment through completion.",
    }


def test_another_chat_cannot_take_the_script_for_an_open_item(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = rpc.call("session.create")["session_id"]
    other = rpc.call("session.create")["session_id"]
    submit = rpc.submit

    def submit_after_other_chat(session_id: str, text: str) -> list[dict[str, Any]]:
        fake_openai.reply("The weather is clear.")
        events = submit(other, "What is the weather like?")
        assert events[-1]["payload"]["text"] == "The weather is clear."
        return submit(session_id, text)

    monkeypatch.setattr(rpc, "submit", submit_after_other_chat)

    result = perform(fake_openai, rpc, session, initial("pricing", "pricing-thread"))

    assert result["item"]["source_refs"][0]["resource"] == "pricing-thread"


def test_one_outcome_keeps_cross_app_references_through_payment(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
) -> None:
    session = rpc.call("session.create")["session_id"]
    item = perform(fake_openai, rpc, session, initial("acme-payment-123", "thread-123"))["item"]
    assert item["source_refs"][0]["resource"] == "thread-123"
    reference = {
        "source": "stripe.invoice",
        "connection_id": "acme-stripe",
        "resource": "invoice-123",
        "quote": "Invoice 123",
    }
    for revision, text, waiting in [
        (1, "PO received; prepare invoice.", "user"),
        (2, "Invoice issued; payment remains.", "them"),
    ]:
        item = perform(
            fake_openai,
            rpc,
            session,
            {
                "action": "advance",
                "id": item["id"],
                "expected_revision": revision,
                "text": text,
                "next": "Check the next unfinished step.",
                "waiting_on": waiting,
                "source_refs": [*item["source_refs"], reference],
                "evidence": "Rep confirmed this stage, with payment still outstanding.",
            },
        )["item"]
        assert item["status"] == "open"
    assert len(item["source_refs"]) == 2
    state = perform(fake_openai, rpc, session, {"action": "get", "id": item["id"]})
    assert len(state["history"]) == 3
    assert all(entry["at"] > 0 and entry["evidence"] for entry in state["history"])
    resolved = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "resolve",
            "id": item["id"],
            "expected_revision": 3,
            "resolution": "fulfilled",
            "evidence": "Rep verified invoice 123 payment receipt.",
        },
    )["item"]
    assert resolved["id"] == item["id"] and resolved["status"] == "fulfilled"
    active = perform(fake_openai, rpc, session, {"action": "search"})
    assert active["total"] == 0
    archived = perform(fake_openai, rpc, session, {"action": "get", "id": item["id"]})
    assert len(archived["history"]) == 4
    assert rpc.call("execution.list")["cards"] == [], rpc.call("execution.list")


def test_exact_source_matching_returns_candidates_without_merging_distinct_obligations(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
) -> None:
    session = rpc.call("session.create")["session_id"]
    one = perform(fake_openai, rpc, session, initial("payment-one", "thread-one"))["item"]
    two = perform(fake_openai, rpc, session, initial("payment-two", "thread-one"))["item"]
    three = perform(fake_openai, rpc, session, initial("payment-three", "thread-two"))["item"]
    found = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "search",
            "source_ref": {
                "source": "mail.thread",
                "connection_id": "acme-mail",
                "resource": "thread-one",
            },
        },
    )
    assert {item["id"] for item in found["items"]} == {one["id"], two["id"]}
    assert three["id"] not in {item["id"] for item in found["items"]}
    # The same heading about the same source again lands on the item it already is.
    duplicate = perform(fake_openai, rpc, session, initial("payment-one", "thread-one"))
    assert (duplicate["item"]["id"], duplicate["item"]["revision"]) == (one["id"], 1)
    # About another source it is another item: Atlas reads the file to reuse one across sources.
    other = perform(fake_openai, rpc, session, initial("payment-one", "different-thread"))
    assert other["item"]["id"] != one["id"]


def test_drop_and_resolution_remain_archived_and_cannot_be_reopened_by_stale_evidence(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
) -> None:
    session = rpc.call("session.create")["session_id"]
    item = perform(fake_openai, rpc, session, initial("dropped-opportunity", "thread-dropped"))[
        "item"
    ]
    dropped = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "resolve",
            "id": item["id"],
            "expected_revision": item["revision"],
            "resolution": "dropped",
            "evidence": "Rep explicitly declined this optional opportunity.",
        },
    )["item"]
    rejected = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "resolve",
            "id": item["id"],
            "expected_revision": dropped["revision"],
            "resolution": "fulfilled",
            "evidence": "An old thread suggested the deal might close.",
        },
    )
    assert "error" in rejected
    state = perform(fake_openai, rpc, session, {"action": "get", "id": item["id"]})
    assert state["item"]["status"] == "dropped"
    assert state["item"]["revision"] == 2
    assert len(state["history"]) == 2


def test_private_check_survives_origin_chat_deletion_and_stops_on_early_resolution(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: Any,
) -> None:
    import time
    from datetime import timedelta

    session = rpc.call("session.create")["session_id"]
    item = perform(
        fake_openai,
        rpc,
        session,
        {
            **initial("retained-po", "thread-po"),
            "check_at": clock().timestamp() + 60,
        },
    )["item"]
    rpc.call("session.delete", {"session_id": session})
    before = len(fake_openai.requests)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call({"action": "get", "id": item["id"]})))
    fake_openai.reply("The PO remains pending; stay quiet.")
    clock.now += timedelta(seconds=61)
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < before + 2 or any(
        task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    check_input = str(fake_openai.requests[before]["input"])
    # Every block gives its next check a reason, said before the sources.
    assert "This run follows up Open item " + item["id"] + "." in check_input
    assert "Its sources: " in check_input
    assert "thread-po" in check_input
    assert "mail.thread" in check_input
    outcome = next(
        json.loads(part["output"])["item"]
        for part in reversed(fake_openai.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )
    another = rpc.call("session.create")["session_id"]
    outcome = perform(fake_openai, rpc, another, {"action": "get", "id": item["id"]})["item"]
    resolved = perform(
        fake_openai,
        rpc,
        another,
        {
            "action": "resolve",
            "id": item["id"],
            "expected_revision": outcome["revision"],
            "resolution": "fulfilled",
            "evidence": "Rep verified the payment receipt independently.",
        },
    )
    assert resolved["item"]["status"] == "fulfilled", resolved
    before = len(fake_openai.requests)
    clock.now += timedelta(days=2)
    time.sleep(0.7)
    assert len(fake_openai.requests) == before
    assert rpc.call("execution.list")["cards"] == [], rpc.call("execution.list")


def resolved(fake_openai: FakeOpenAI, rpc: Rpc, session: str, goal: str, thread: str):
    item = perform(fake_openai, rpc, session, initial(goal, thread))["item"]
    return perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "resolve",
            "id": item["id"],
            "expected_revision": item["revision"],
            "resolution": "fulfilled",
            "evidence": "Payment receipt verified.",
        },
    )["item"]


def test_a_recurring_goal_is_tracked_again_after_its_last_occurrence_resolved(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
) -> None:
    session = rpc.call("session.create")["session_id"]
    september = resolved(fake_openai, rpc, session, "acme-monthly-invoice", "thread-september")
    replayed = perform(
        fake_openai, rpc, session, initial("acme-monthly-invoice", "thread-september")
    )["item"]
    assert (replayed["id"], replayed["status"]) == (september["id"], "fulfilled")
    october = perform(
        fake_openai,
        rpc,
        session,
        {
            **initial("acme-monthly-invoice", "thread-october"),
            "text": "October invoice sent; payment remains.",
        },
    )["item"]
    assert october["id"] != september["id"]
    assert october["status"] == "open"
    # The same heading and source as October's open item again lands on it.
    again = perform(
        fake_openai,
        rpc,
        session,
        {
            **initial("acme-monthly-invoice", "thread-october"),
            "text": "October invoice sent; payment remains.",
        },
    )
    assert again["item"]["id"] == october["id"]
    archived = perform(fake_openai, rpc, session, {"action": "get", "id": september["id"]})
    assert archived["item"]["status"] == "fulfilled"


def test_a_reply_on_a_resolved_thread_finds_its_archived_outcome(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
) -> None:
    session = rpc.call("session.create")["session_id"]
    done = resolved(fake_openai, rpc, session, "acme-po-received", "thread-closed")
    found = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "search",
            "source_ref": {
                "source": "mail.thread",
                "connection_id": "acme-mail",
                "resource": "thread-closed",
            },
        },
    )
    assert [(item["id"], item["status"]) for item in found["items"]] == [(done["id"], "fulfilled")]
    assert perform(fake_openai, rpc, session, {"action": "search"})["total"] == 0


def test_resolved_outcomes_remember_source_versions_from_earlier_stages(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    original = initial("invoice-stage-replay", "invoice-thread")
    original["source_refs"][0]["version"] = "pricing-message"
    item = perform(fake_openai, rpc, session, original)["item"]
    later_source = {**item["source_refs"][0], "version": "payment-message"}
    archived = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "resolve",
            "id": item["id"],
            "expected_revision": item["revision"],
            "source_refs": [later_source],
            "resolution": "fulfilled",
            "evidence": "The later payment message verifies the invoice is paid.",
        },
    )["item"]

    replayed = perform(fake_openai, rpc, session, original)["item"]

    assert (replayed["id"], replayed["status"]) == (archived["id"], "fulfilled")
    assert perform(fake_openai, rpc, session, {"action": "search"})["total"] == 0


def test_recurring_outcomes_keep_replay_protection_beyond_twenty_resolutions(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    first = resolved(fake_openai, rpc, session, "recurring-invoice-replay", "invoice-first")
    for occurrence in range(21):
        clock.now += timedelta(seconds=1)
        resolved(
            fake_openai,
            rpc,
            session,
            "recurring-invoice-replay",
            "invoice-later-" + str(occurrence),
        )

    replayed = perform(
        fake_openai, rpc, session, initial("recurring-invoice-replay", "invoice-first")
    )["item"]

    assert (replayed["id"], replayed["status"]) == (first["id"], "fulfilled")
    assert perform(fake_openai, rpc, session, {"action": "search"})["total"] == 0


@pytest.mark.parametrize("resolution", ["fulfilled", "dropped"])
def test_resolving_an_outcome_from_a_promise_settles_that_promise_once(
    fake_openai: FakeOpenAI, rpc: Rpc, resolution: str
) -> None:
    from contextlib import closing

    from atlas.store import observations, promise_observations
    from atlas.store.db import connect
    from tests.store.rolodex_page_records import keep, person

    pricing = {
        "who": "user",
        "what": "Send the pricing",
        "due": "2026-10-16",
        "source": "raw/2026/10/gm-1.md",
    }
    keep(person("Dan Reyes", "dan@acme.com", owes=[pricing]))
    promise = "people/dan-reyes.md#Send the pricing"
    with closing(connect()) as database:
        [seen] = promise_observations.pending_promises(database, 1791558000)
        observations.receive(database, seen, 1791558000)
    session = rpc.call("session.create")["session_id"]
    item = perform(
        fake_openai,
        rpc,
        session,
        {
            **initial("dan-pricing", "pricing-thread"),
            "source_refs": [
                {"source": "atlas.commitment", "connection_id": "local", "resource": promise}
            ],
        },
    )["item"]
    perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "resolve",
            "id": item["id"],
            "expected_revision": 1,
            "resolution": resolution,
            "evidence": "The pricing went to Dan on Friday.",
        },
    )
    # The next reading takes it off Dan's page: that starts no new investigation.
    keep(person("Dan Reyes", "dan@acme.com"))
    with closing(connect()) as database:
        assert promise_observations.pending_promises(database, 1791558000) == []
