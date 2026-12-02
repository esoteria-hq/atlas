"""Open items are a private working document, maintained through Atlas's public conversations."""

from tests.api.model_calls import wait_progressing
from tests.api.open_item_steps import into_an_ask_box
from tests.api.open_item_writes import block, file_call
from tests.api.rpc import Rpc
from tests.api.tool_runs import steps
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD


def test_atlas_keeps_a_pending_outcome_after_the_email_step(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "acme-pilot-payment",
                    "text": "Acme pricing sent; waiting for the PO.",
                    "done_when": "Acme pilot payment is verified.",
                    "next": "Check for the PO, then prepare the invoice.",
                    "waiting_on": "them",
                    "check_at": 1791648000,
                    "evidence": "The rep asked for payment follow-through.",
                }
            ),
        )
    )
    fake_openai.reply("I will keep track of the remaining steps.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Track Acme until the pilot payment arrives; pricing was sent.")
    assert any(step["ok"] is True for step in steps(session))
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call({"action": "read"})))
    fake_openai.reply("Acme is still waiting for the PO.")
    rpc.submit(session, "What remains?")
    request = str(fake_openai.requests[-1])
    assert "Acme pricing sent; waiting for the PO." in request
    assert "Acme pilot payment is verified." in request
    assert "version" in request
    assert rpc.call("execution.list")["cards"] == []


def test_pending_outcome_advances_in_place_and_rejects_stale_edits(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    import json

    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "acme-payment",
                    "text": "Pricing sent; PO is next.",
                    "done_when": "Payment is verified.",
                    "next": "Check the PO.",
                    "waiting_on": "them",
                    "check_at": 1791648000,
                    "evidence": "Rep: track Acme payment.",
                }
            ),
        )
    )
    fake_openai.reply("Tracking the outcome.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Track Acme payment, not just the pricing email.")
    outputs = [
        json.loads(part["output"])
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]
    item = outputs[-1]["item"]
    # The item's version a read gave before the PO arrived: a write carrying it later is stale.
    stale = item["revision"]
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "edit",
                    "id": item["id"],
                    "expected_revision": 1,
                    "text": "PO received; invoice is next.",
                    "next": "Prepare the invoice.",
                    "waiting_on": "user",
                    "check_at": 1791734400,
                    "evidence": "Rep: the PO arrived.",
                }
            ),
        )
    )
    fake_openai.reply("The same outcome now needs its invoice.")
    rpc.submit(session, "The PO arrived; advance that outcome.")
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            {
                "action": "write",
                "block": block({"text": "Stale pricing state.", "waiting_on": "them"}).replace(
                    "## Stale pricing state.", f"## Stale pricing state. (id: {item['id']})"
                ),
                "version": stale,
                "evidence": "Old state.",
            },
        )
    )
    fake_openai.reply("The newer stage is preserved.")
    rpc.submit(session, "Do not overwrite newer progress.")
    request = str(fake_openai.requests[-1]["input"])
    assert f"Item {item['id']} changed since you read it" in request
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call({"action": "get", "id": item["id"]})))
    fake_openai.reply("Invoice preparation remains.")
    rpc.submit(session, "Read the current outcome and its evidence.")
    outputs = [
        json.loads(part["output"])
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]
    state = outputs[-1]
    assert state["item"]["status"] == "open"
    assert state["item"]["text"] == "PO received; invoice is next."
    assert state["item"]["done_when"] == "Payment is verified."
    assert [step["revision"] for step in state["history"]] == [1, 2]


def test_open_item_check_runs_without_creating_a_routine_tile(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    import time
    from datetime import timedelta

    before = rpc.call("routine.list")["routines"]
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "acme-next-po",
                    "text": "Waiting for the Acme PO.",
                    "done_when": "PO accepted.",
                    "next": "Read current mail for the PO.",
                    "waiting_on": "them",
                    "check_at": clock().timestamp() + 60,
                    "evidence": "Rep asked to follow the PO.",
                }
            ),
        )
    )
    fake_openai.reply("I will follow the PO.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Keep track of the Acme PO.")
    # An ask box's item: its check is a Wake-up's, not a Comeback in a chat.
    into_an_ask_box(session)
    assert rpc.call("routine.list")["routines"] == before
    fake_openai.reply(
        ToolCall("UpdateOpenItems", file_call({"action": "search", "query": "acme-next-po"}))
    )
    fake_openai.reply("Nothing has changed; no useful communication.")
    clock.now += timedelta(seconds=61)
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < 4:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert "acme-next-po" in str(fake_openai.requests[-1]["input"])
    assert rpc.call("execution.list")["cards"] == []
    # A check that left no reason to look again leaves no next one: the item waits for news.
    clock.now += timedelta(days=1, seconds=1)
    time.sleep(1)
    assert len(fake_openai.requests) == 4
    assert rpc.call("execution.list")["cards"] == []


def test_pause_preserves_the_obligation_and_prevents_the_scheduled_followup(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    import json
    import time
    from datetime import timedelta

    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "bill-acme",
                    "text": "Acme invoice is unpaid.",
                    "done_when": "Payment is verified.",
                    "next": "Check invoice payment.",
                    "waiting_on": "them",
                    "check_at": clock().timestamp() + 60,
                    "evidence": "Rep: follow the unpaid invoice.",
                }
            ),
        )
    )
    fake_openai.reply("The invoice is tracked.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Track Acme invoice payment.")
    item = next(
        json.loads(part["output"])["item"]
        for part in reversed(fake_openai.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "edit",
                    "id": item["id"],
                    "expected_revision": 1,
                    "monitoring": "paused",
                    "inactive_reason": "Rep asked to pause follow-ups.",
                    "evidence": "Rep: pause this follow-up.",
                }
            ),
        )
    )
    fake_openai.reply("Follow-ups are paused; the bill remains unpaid.")
    rpc.submit(session, "Pause that invoice follow-up, but preserve the bill.")
    count = len(fake_openai.requests)
    clock.now += timedelta(seconds=61)
    time.sleep(0.65)
    assert len(fake_openai.requests) == count
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call({"action": "get", "id": item["id"]})))
    fake_openai.reply("The invoice remains pending with monitoring paused.")
    rpc.submit(session, "What remains on that invoice?")
    state = next(
        json.loads(part["output"])["item"]
        for part in reversed(fake_openai.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )
    assert state["status"] == "open"
    assert state["monitoring"] == "paused"


def test_initially_paused_outcome_retains_its_inactive_state_without_a_check(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    import json

    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "paused-invoice",
                    "text": "The invoice remains unpaid.",
                    "done_when": "Payment is verified.",
                    "next": "Resume only when the rep asks.",
                    "waiting_on": "them",
                    "check_at": None,
                    "monitoring": "paused",
                    "inactive_reason": "Rep paused follow-ups.",
                    "evidence": "Rep: keep the obligation, with follow-ups paused.",
                }
            ),
        )
    )
    fake_openai.reply("The bill remains tracked with follow-ups paused.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Track the unpaid bill but keep its follow-ups paused.")
    item = next(
        json.loads(part["output"])["item"]
        for part in reversed(fake_openai.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )
    assert item["monitoring"] == "paused"
    assert item["check_at"] is None
    assert item["status"] == "open"
    assert rpc.call("execution.list")["cards"] == []


def test_a_paused_outcome_added_with_no_check_time_at_all_is_kept(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Seen 2026-10-20: an add that left check_at out failed with KeyError: 'check_at'.
    import json

    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "ten-account-workbook",
                    "text": "Complete the ten-account workbook.",
                    "done_when": "The ten-account workbook is delivered.",
                    "next": "Wait for the user's continue.",
                    "waiting_on": "them",
                    "monitoring": "paused",
                    "inactive_reason": "Waiting for the user's continue.",
                    "evidence": "Rep: wait for my continue.",
                }
            ),
        )
    )
    fake_openai.reply("Kept, waiting for you.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Track the workbook but wait for my continue.")
    output = next(
        json.loads(part["output"])
        for part in reversed(fake_openai.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )
    assert output["item"]["monitoring"] == "paused"
    assert output["item"]["check_at"] is None


def test_explicit_resume_after_stop_arranges_a_fresh_check(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    import json
    import time
    from datetime import timedelta

    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "resumable-po",
                    "text": "Wait for Acme's PO.",
                    "done_when": "PO verified.",
                    "next": "Read the current conversation.",
                    "waiting_on": "them",
                    "check_at": clock().timestamp() + 60,
                    "evidence": "Rep asked to track the PO.",
                }
            ),
        )
    )
    fake_openai.reply("Tracking the PO.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Track the Acme PO.")
    outputs = [
        json.loads(part["output"])
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]
    item = outputs[-1]["item"]
    creator = rpc.call("task.list", {"session_id": session})["tasks"][0]
    rpc.call("task.stop", {"task_id": creator["id"]})
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call({"action": "get", "id": item["id"]})))
    fake_openai.reply("The outcome remains pending while monitoring is stopped.")
    rpc.submit(session, "Read the stopped outcome.")
    outputs = [
        json.loads(part["output"])
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]
    stopped = outputs[-1]["item"]
    assert stopped["monitoring"] == "stopped"
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "edit",
                    "id": item["id"],
                    "expected_revision": stopped["revision"],
                    "monitoring": "active",
                    "inactive_reason": "",
                    "check_at": clock().timestamp() + 60,
                    "evidence": "Rep explicitly resumed PO monitoring.",
                }
            ),
        )
    )
    fake_openai.reply("Resumed with a new check time.")
    rpc.submit(session, "Resume monitoring that PO and check in one minute.")
    before = len(fake_openai.requests)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call({"action": "get", "id": item["id"]})))
    fake_openai.reply("The PO is still pending; stay quiet.")
    clock.now += timedelta(seconds=61)
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < before + 2:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert "Wait for Acme" in str(fake_openai.requests[-1]["input"])
    assert rpc.call("execution.list")["cards"] == []


def test_more_than_32_checks_can_keep_advancing_and_then_resolve_the_same_outcome(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    import json
    from datetime import timedelta

    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "long-lived-renewal",
                    "text": "Follow the renewal.",
                    "done_when": "Renewal accepted.",
                    "next": "Check its current stage.",
                    "waiting_on": "them",
                    "check_at": clock().timestamp() + 60,
                    "evidence": "Rep asked for renewal follow-through.",
                }
            ),
        )
    )
    fake_openai.reply("Following the renewal privately.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Follow the renewal until it is accepted.")
    # An ask box's item: each check is a Wake-up's, not a Comeback in a chat.
    into_an_ask_box(session)
    outputs = [
        json.loads(part["output"])
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]
    item = outputs[-1]["item"]
    for revision in range(1, 35):
        before = len(fake_openai.requests)
        args: dict[str, object] = {
            "action": "edit" if revision < 34 else "resolve",
            "id": item["id"],
            "expected_revision": revision,
            "evidence": "Current renewal stage checked."
            if revision < 34
            else "Rep acceptance verified.",
        }
        if revision < 34:
            args["check_at"] = clock().timestamp() + 121
        else:
            args["resolution"] = "fulfilled"
        fake_openai.reply(ToolCall("UpdateOpenItems", file_call(args)))
        fake_openai.reply("Bookkeeping only; stay quiet.")
        clock.now += timedelta(seconds=61)
        wait_progressing(rpc, fake_openai, before + 2)
        outputs = [
            json.loads(part["output"])
            for part in fake_openai.requests[-1]["input"]
            if part.get("type") == "function_call_output"
        ]
        assert "error" not in outputs[-1], outputs[-1]
        current = max(rpc.call("task.list")["tasks"], key=lambda task: task["created_at"])
        assert current["status"] == "completed", current

    assert outputs[-1]["item"]["status"] == "fulfilled"
    assert rpc.call("execution.list")["cards"] == []


def test_inherited_deadline_preserves_a_pending_outcome_with_inactive_monitoring(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    import json
    import time
    from datetime import timedelta

    from tests.api.routine_tool_calls import creates
    from tests.api.test_automatic_routines import follow_up, settled

    creates(
        fake_openai,
        follow_up(
            clock,
            instruction="Remind me about invoice 123\nFinished when: Invoice paid.",
            at=(clock() + timedelta(minutes=1)).replace(tzinfo=None).isoformat(),
            ends_at=(clock() + timedelta(hours=2)).timestamp(),
        ),
    )
    fake_openai.reply("The invoice check is bounded by the requested deadline.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Follow invoice 123 for two hours, then stop automatic checks.")
    routine = next(r for r in rpc.call("routine.list")["routines"] if r["automation"])
    fake_openai.reply(
        ToolCall(
            "CallDynamicTool",
            {
                "namespace": "atlas",
                "toolName": "UpdateOpenItems",
                "arguments": {
                    "action": "write",
                    "block": (
                        "## Invoice 123 remains unpaid.\n"
                        "- Done when: Payment is verified.\n"
                        "- Deadline: none\n"
                        f"- Opened: {clock():%Y-%m-%d}\n"
                        "- People: none\n"
                        "- Whose move: them\n"
                        "- Tracking: active\n"
                        f"- Next check: {clock() + timedelta(hours=1):%Y-%m-%d %H:%M}"
                        " (read current payment status)"
                    ),
                    "evidence": "The rep asked for bounded invoice follow-through.",
                },
            },
        )
    )
    fake_openai.reply("The unfinished invoice is tracked privately.")
    task = rpc.call("routine.run", {"routine_id": routine["id"]})
    assert settled(rpc, task["task_id"])["status"] == "completed"
    outputs = [
        json.loads(part["output"])
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]
    assert "item" in outputs[-1], outputs[-1]
    item = outputs[-1]["item"]
    clock.now += timedelta(hours=3)
    time.sleep(0.8)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call({"action": "get", "id": item["id"]})))
    fake_openai.reply("The invoice remains unpaid; the check horizon ended.")
    rpc.submit(session, "What remains after that follow-up deadline?")
    state = next(
        json.loads(part["output"])["item"]
        for part in reversed(fake_openai.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )
    assert state["status"] == "open"
    assert state["monitoring"] == "paused"
    assert state["check_at"] is None
    assert "horizon" in state["inactive_reason"]
    # Monitoring that ends undone is never silent: one stuck card tells the rep.
    [card] = [c for c in rpc.call("execution.list")["cards"] if c["stuck_reason"]]
    assert card["needs_you"] is True
    assert card["stuck_reason"] == (
        "Atlas stopped checking on “Invoice 123 remains unpaid.”: its deadline passed and it"
        " isn't done yet. Check on it yourself, or ask Atlas to keep following it."
    )
    # Its fix is one the engine carries out: Try again runs Atlas on it.
    fake_openai.reply("Invoice 123 is still unpaid.")
    assert rpc.call("task.continue", {"task_id": card["id"]})["accepted"] is True


def _tracked(fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, goal: str):
    from tests.api.test_open_item_identity import perform

    session = rpc.call("session.create")["session_id"]
    item = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "add",
            "goal_key": goal,
            "text": "Waiting for the Acme PO.",
            "done_when": "PO accepted.",
            "next": "Read current mail for the PO.",
            "waiting_on": "them",
            "check_at": clock().timestamp() + 60,
            "evidence": "Rep asked to follow the PO.",
        },
    )["item"]
    into_an_ask_box(session)
    return session, item


def _check(rpc: Rpc, *statuses: str):
    import time

    deadline = time.monotonic() + HANG_GUARD
    while True:
        checks = [task for task in rpc.call("task.list")["tasks"] if task["status"] in statuses]
        if checks:
            return checks[0]
        assert time.monotonic() < deadline, rpc.call("task.list")
        time.sleep(0.02)


def test_a_failed_check_keeps_a_later_check_for_the_still_pending_outcome(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    import time
    from datetime import UTC, datetime, timedelta

    from tests.api.test_open_item_identity import perform

    session, item = _tracked(fake_openai, rpc, clock, "failing-check-po")
    fake_openai.fail(400, "invalid_request_error")
    clock.now += timedelta(seconds=61)
    _check(rpc, "failed")
    state = perform(fake_openai, rpc, session, {"action": "get", "id": item["id"]})["item"]
    assert state["status"] == "open" and state["monitoring"] == "active"
    assert state["check_at"] > clock().timestamp()
    before = len(fake_openai.requests)
    fake_openai.reply("Still pending; stay quiet.")
    clock.now = datetime.fromtimestamp(state["check_at"], UTC) + timedelta(seconds=1)
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < before + 1:
        assert time.monotonic() < deadline
        time.sleep(0.02)


def test_the_reps_stop_on_a_check_card_pauses_monitoring_with_its_reason(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    import time
    from datetime import timedelta

    from tests.api.test_open_item_identity import perform
    from tests.api.test_proactive_card_recovery import waiting_card

    session, item = _tracked(fake_openai, rpc, clock, "stopped-check-po")
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "questions": [
                    {
                        "question": "Which Acme contact should I check with?",
                        "options": ["Dana", "Lee"],
                    }
                ]
            },
        )
    )
    clock.now += timedelta(seconds=61)
    card = waiting_card(rpc)
    assert rpc.call("task.stop", {"task_id": card["id"]})["accepted"]
    state = perform(fake_openai, rpc, session, {"action": "get", "id": item["id"]})["item"]
    assert state["status"] == "open"
    assert state["monitoring"] == "paused"
    assert "stopped" in state["inactive_reason"]
    assert state["check_at"] is None
    before = len(fake_openai.requests)
    clock.now += timedelta(days=2)
    time.sleep(0.7)
    assert len(fake_openai.requests) == before


def test_dismissing_a_card_keeps_following_its_open_items(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    """Dismiss hides the card and stops the work waiting on the user; the Open items stay
    followed, the card's own and those its work added (ADR 2026-10-14: hiding a card changes
    attention, never the outcome)."""
    from contextlib import closing
    from datetime import timedelta

    from atlas.store.db import connect
    from tests.api.test_proactive_card_recovery import waiting_card

    _, item = _tracked(fake_openai, rpc, clock, "dismissed-check-po")
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "acme-invoice",
                    "text": "Acme's invoice is due after the PO.",
                    "done_when": "Invoice paid.",
                    "next": "Check the invoice once the PO is in.",
                    "waiting_on": "them",
                    "check_at": clock().timestamp() + 7200,
                    "evidence": "The PO thread says an invoice follows.",
                }
            ),
        )
    )
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "edit",
                    "id": item["id"],
                    "expected_revision": item["revision"],
                    "check_at": clock().timestamp() + 3600,
                    "check_reason": "Acme promised the PO in one hour.",
                    "evidence": "The buyer's reply gives the PO's arrival time.",
                }
            ),
        )
    )
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "open_item": item["id"],
                "questions": [
                    {"question": "Which Acme contact owns the PO?", "options": ["Dana", "Sam"]}
                ],
            },
        )
    )
    clock.now += timedelta(seconds=61)
    card = waiting_card(rpc)
    question = rpc.call("task.questions", {"task_id": card["id"]})

    rpc.call(
        "execution.attention",
        {
            "task_id": card["id"],
            "action": "dismiss",
            "question_id": question["question_id"],
            "question_task_id": card["id"],
        },
    )

    with closing(connect()) as database:
        followed = database.execute(
            "SELECT text,status,monitoring,check_at>? FROM open_items ORDER BY text",
            (clock().timestamp(),),
        ).fetchall()
    assert followed == [
        ("Acme's invoice is due after the PO.", "open", "active", 1),
        ("Waiting for the Acme PO.", "open", "active", 1),
    ], item
