"""The task note's state (`task_context.instructions`): how the task started, what is current at
this call, and what happened."""

import json
import re
import sqlite3
from collections.abc import Collection, Iterator
from contextlib import closing
from datetime import UTC, datetime
from typing import Any, cast

import pytest

from atlas.harness.task_authority import STANDING_PURPOSE
from atlas.harness.task_context import TASK_CONTEXT_MARKER, instructions
from atlas.memory.store import MemoryStore
from atlas.store import (
    action_reviews,
    approvals,
    email_draft_saves,
    execution_cards,
    open_items,
    saved_results,
    task_directions,
    tasks,
)
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.tools.capabilities import capability_line
from atlas.tools.registry import ToolContext
from atlas.tools.tool_context import RunContext
from tests.store.work_origins import NOW, asked, run_of, saved_routine, subagent, woken

EVERY_NOTE = [
    "task_id",
    "origin",
    "now",
    "connected_now",
    "user_directions",
    "trigger",
    "todos",
    "status",
    "wait_reason",
    "checkpoint",
    "recorded_steps",
    "action_cards",
    "child_outcomes",
]


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


def _state(
    database: sqlite3.Connection, task: tasks.Task, tools: Collection[str] = ()
) -> dict[str, Any]:
    context = _context(database, task)
    note = instructions(database, task, now=context.clock(), tool_names=tools, context=context)
    framed = note.split(TASK_CONTEXT_MARKER, 1)[1]
    state, _ = json.JSONDecoder().raw_decode(framed[framed.index("{") :])
    return state


def _context(database: sqlite3.Connection, task: tasks.Task) -> ToolContext:
    return ToolContext(
        task.session_id,
        MemoryStore(),
        database,
        clock=lambda: datetime.fromtimestamp(NOW + 60, UTC),
        run_state=RunContext(task=task),
    )


def test_the_note_says_whose_words_direct_a_chat_and_what_is_current_now(
    database: sqlite3.Connection,
) -> None:
    save_connection(
        database, provider="google", address="dana@acme.io", name="Dana", scopes=(), now=NOW
    )
    request = asked(database, "Draft a renewal note to Acme")
    task_directions.add_authority(database, request.id, "Keep it under 100 words", now=NOW + 30)

    context = _context(database, request)
    note = instructions(database, request, now=context.clock(), context=context)
    state = _state(database, request)

    assert note.startswith("\n\n[CURRENT TASK]\nKeep working on this task until it is done")
    assert "standing_purpose is Atlas's own standing purpose, for work it started itself." in note
    assert "authorizes only" not in note and "keeping the user's CRM current" not in note
    assert "recorded_steps and action_cards record what actually happened, and win" in note
    assert not re.search(r"\brep\b|\brep's\b", note)
    assert [key for key in state if key in EVERY_NOTE] == EVERY_NOTE
    assert state["origin"] == "chat"
    assert "2027" in state["now"] or "2026" in state["now"]
    assert state["connected_now"] == ["dana@acme.io (Google)"]
    assert [direction["text"] for direction in state["user_directions"]] == [
        "Draft a renewal note to Acme",
        "Keep it under 100 words",
    ]
    assert all(direction["given_at"] for direction in state["user_directions"])
    assert "routine_mandate" not in state
    assert "standing_purpose" not in state
    assert "assignment" not in state
    assert state["trigger"] is None


def test_compose_is_its_own_origin(database: sqlite3.Connection) -> None:
    request = asked(database, "Reply to Dana", trigger="compose")

    assert _state(database, request)["origin"] == "compose"


def test_a_routine_run_carries_its_mandate_apart_from_the_users_words(
    database: sqlite3.Connection,
) -> None:
    routine = saved_routine(database)
    run = run_of(database, routine)

    state = _state(database, run)

    assert state["origin"] == "routine"
    assert state["user_directions"] == []
    assert state["routine_mandate"]["instruction"] == routine.instruction
    assert "standing_purpose" not in state


def test_atlas_own_wake_up_carries_its_standing_purpose_and_the_change_as_its_trigger(
    database: sqlite3.Connection,
) -> None:
    wake_up = woken(database, "Acme's deal moved to Negotiation")

    state = _state(database, wake_up)

    assert state["origin"] == "atlas_initiated"
    assert state["user_directions"] == []
    assert state["standing_purpose"] == STANDING_PURPOSE
    assert "Acme's deal moved to Negotiation" in state["trigger"]
    assert "routine_mandate" not in state


def test_a_subagent_reads_its_assignment_within_its_parents_directions(
    database: sqlite3.Connection,
) -> None:
    request = asked(database, "Research Acme")
    job = subagent(database, request, "Read Acme's pricing page")

    state = _state(database, job)

    assert state["origin"] == "subagent"
    assert state["assignment"] == "Read Acme's pricing page"
    assert [d["text"] for d in state["user_directions"]] == ["Research Acme"]


def test_a_checkpoint_says_when_it_was_written(database: sqlite3.Connection) -> None:
    request = asked(database, "Build the list")
    database.execute(
        "INSERT INTO task_checkpoints VALUES (?,1,'r','{}','Found 12 of 40 so far',?)",
        (request.id, NOW + 120),
    )

    checkpoint = _state(database, request)["checkpoint"]

    assert checkpoint["text"] == "Found 12 of 40 so far"
    assert checkpoint["written_at"]


def test_each_card_says_its_target_outcome_and_receipt(database: sqlite3.Connection) -> None:
    request = asked(database, "Email Dana the deck")
    card = approvals.create_card(
        database,
        session_id=request.session_id,
        tool_call_id="call-1",
        connection_id=None,
        account="maya@northwind.io",
        kind="email.send",
        payload={"to": ["dana@acme.io"], "subject": "Deck"},
        summary="Email to dana@acme.io",
        now=NOW,
    )
    action_reviews.bind(database, card.id, request)
    approvals.start_sending(database, card.id, card.payload, now=NOW)
    approvals.finish(database, card.id, "sent", result_id="msg-9")

    [sent] = json.loads(_state(database, request)["action_cards"])

    assert sent["id"] == card.id
    assert sent["status"] == "sent"
    assert "dana@acme.io" in sent["target"]
    assert sent["receipt"] == "msg-9"
    assert "outcome" in sent


def test_the_note_carries_the_live_capability_line_for_the_runs_tools(
    database: sqlite3.Connection,
) -> None:
    request = asked(database, "Find Dana's last email")
    context = _context(database, request)

    note = instructions(
        database, request, now=context.clock(), tool_names={"SearchEmailThreads"}, context=context
    )

    assert capability_line({"SearchEmailThreads"}, context) in note


PILOT = {"to": ["dana@acme.io"], "subject": "Pilot", "body": "Hi Dana, the pilot starts Monday."}


def _decided(
    database: sqlite3.Connection, task: tasks.Task, sent: dict[str, Any] | None
) -> approvals.Card:
    card = approvals.create_card(
        database,
        session_id=task.session_id,
        tool_call_id="call-1",
        connection_id=None,
        account="maya@northwind.io",
        kind="email.send",
        payload=PILOT,
        summary="Email to dana@acme.io",
        now=NOW,
    )
    action_reviews.bind(database, card.id, task)
    if sent is None:
        approvals.dismiss(database, card.id, now=NOW + 30)
    else:
        approvals.start_sending(database, card.id, sent, now=NOW + 30)
        approvals.finish(database, card.id, "sent", result_id="msg-9")
    return card


def _on_an_item(database: sqlite3.Connection) -> tuple[tasks.Task, open_items.Item]:
    wake_up = woken(database, "Dana asked when the pilot starts")
    item = open_items.add(
        database,
        {
            "goal_key": "acme-pilot",
            "text": "Get Dana the pilot's start date.",
            "done_when": "Dana has the start date.",
            "next": "Reply to Dana.",
            "waiting_on": "user",
            "check_at": NOW + 86400,
        },
        evidence="Dana asked when the pilot starts.",
        task_id="",
        now=NOW,
    )
    execution_cards.belong(database, wake_up.id, item.id)
    return wake_up, item


def test_a_sent_card_says_what_went_after_the_users_edits_and_its_open_item_as_it_stands(
    database: sqlite3.Connection,
) -> None:
    wake_up, item = _on_an_item(database)
    edited = {**PILOT, "body": "Hi Dana, the pilot starts Monday. I'll loop in our CTO."}
    _decided(database, wake_up, edited)

    [sent] = json.loads(_state(database, wake_up)["action_cards"])

    assert sent["what_went"] == {
        "to": ["dana@acme.io"],
        "subject": "Pilot",
        "body": "Hi Dana, the pilot starts Monday. I'll loop in our CTO.",
    }
    assert sent["edited_by_user"] == ["body"]
    assert "body" not in sent["payload"]
    assert sent["open_item"]["id"] == item.id
    assert sent["open_item"]["status"] == "open"
    assert sent["open_item"]["text"] == "Get Dana the pilot's start date."
    assert sent["open_item"]["next"] == "Reply to Dana."
    assert sent["open_item"]["waiting_on"] == "user"
    assert sent["open_item"]["done_when"] == "Dana has the start date."
    assert sent["open_item"]["check_at"]


def test_a_long_sent_text_keeps_its_start_and_says_where_the_whole_of_it_is_saved(
    database: sqlite3.Connection,
) -> None:
    wake_up, _ = _on_an_item(database)
    body = " ".join(f"word{n}" for n in range(1_000)) + " I'll loop in our CTO."
    _decided(database, wake_up, {**PILOT, "body": body})

    [sent] = json.loads(_state(database, wake_up)["action_cards"])

    told = sent["what_went"]["body"]
    assert told.startswith("word0 word1")
    assert len(told) < 2_200
    [path] = re.findall(r"saved as (saved/\S+?\.txt)", told)
    name = path.removeprefix("saved/").removesuffix(".txt")
    assert "I'll loop in our CTO." in "\n".join(saved_results.lines(wake_up.session_id, name))


def test_a_dismissed_card_names_its_open_item_still_open_and_nothing_went(
    database: sqlite3.Connection,
) -> None:
    wake_up, item = _on_an_item(database)
    _decided(database, wake_up, None)

    [dismissed] = json.loads(_state(database, wake_up)["action_cards"])

    assert dismissed["status"] == "dismissed"
    assert (dismissed["open_item"]["id"], dismissed["open_item"]["status"]) == (item.id, "open")
    assert "what_went" not in dismissed
    assert dismissed["payload"]["body"] == PILOT["body"]


def test_a_card_of_the_users_own_request_names_no_open_item(
    database: sqlite3.Connection,
) -> None:
    request = asked(database, "Tell Dana the pilot starts Monday")
    _decided(database, request, PILOT)

    [sent] = json.loads(_state(database, request)["action_cards"])

    assert "open_item" not in sent
    assert "edited_by_user" not in sent
    assert sent["what_went"]["body"] == PILOT["body"]


def _dismissed_by_the_user(database: sqlite3.Connection, to: str, thread: str, at: float) -> None:
    earlier = woken(database, "Kush wrote about Brace")
    card = approvals.create_card(
        database,
        session_id=earlier.session_id,
        tool_call_id="call-1",
        connection_id=None,
        account="rowan@example.com",
        kind="email.send",
        payload={"to": [to], "subject": "Re: love your work", "thread_id": thread},
        summary=f"Email to {to}: Re: love your work",
        now=at - 60,
    )
    approvals.dismiss(database, card.id, now=at, by="pressed")


def test_work_nobody_asked_for_reads_the_cards_the_user_dismissed_lately(
    database: sqlite3.Connection,
) -> None:
    _dismissed_by_the_user(database, "kush@brace.so", "1a154a40455a5fa8", NOW - 120)
    _dismissed_by_the_user(database, "old@acme.io", "1a-old", NOW - 31 * 86400)

    wake_up = woken(database)

    [kush] = _state(database, wake_up)["dismissed_cards"]

    assert kush == {
        "card": "Email to kush@brace.so: Re: love your work",
        "dismissed_at": "2027-01-15T07:58+00:00",
        "to": ["kush@brace.so"],
        "thread_id": "1a154a40455a5fa8",
    }
    assert _state(database, subagent(database, wake_up, "Read Kush's thread"))["dismissed_cards"]


def test_a_reply_the_user_saved_to_drafts_is_not_read_as_one_they_dismissed(
    database: sqlite3.Connection,
) -> None:
    _dismissed_by_the_user(database, "kush@brace.so", "1a154a40455a5fa8", NOW - 120)
    earlier = woken(database, "Priya wrote about the pilot")
    saved = approvals.create_card(
        database,
        session_id=earlier.session_id,
        tool_call_id="call-2",
        connection_id=None,
        account="rowan@example.com",
        kind="email.send",
        payload={"to": ["priya@acme.io"], "subject": "Re: pilot", "thread_id": "1a-priya"},
        summary="Email to priya@acme.io: Re: pilot",
        now=NOW - 180,
    )
    assert email_draft_saves.claim(database, saved, saved.payload, now=NOW - 60) is not None
    email_draft_saves.saved(
        database,
        saved.id,
        problem="Saved to your Gmail Drafts.",
        draft_id="draft-1",
        mailbox="Gmail",
    )

    listed = _state(database, woken(database))["dismissed_cards"]

    assert [card["to"] for card in listed] == [["kush@brace.so"]]


def test_the_users_own_request_reads_no_list_of_dismissed_cards(
    database: sqlite3.Connection,
) -> None:
    _dismissed_by_the_user(database, "kush@brace.so", "1a154a40455a5fa8", NOW - 120)

    assert "dismissed_cards" not in _state(database, asked(database, "Reply to Kush"))


def _trusted_state(trusted_text: str) -> dict[str, Any]:
    framed = trusted_text.split("[CURRENT TASK]\n", 1)[1]
    parsed, _ = json.JSONDecoder().raw_decode(framed[framed.index("{") :])
    return parsed


def _setup_delta_chat(
    database: sqlite3.Connection,
) -> tuple[tasks.Task, ToolContext, list[dict[str, object]]]:
    from atlas.store import auto_review_rules, chat_areas, permission_levels

    gmail = save_connection(
        database, provider="google", address="dana@acme.io", name="Dana", scopes=(), now=NOW
    )
    permission_levels.set_permission(database, gmail.id, "SendEmail", drafts_off=True, now=NOW)
    auto_review_rules.add_rule(
        database, "Allow updates to Acme", "allow_automatically", "settings", now=NOW
    )
    request = asked(database, "Draft a renewal note to Acme")
    chat_areas.started_from(database, request.session_id, area="finance", starter=None)
    tools: list[dict[str, object]] = [{"type": "function", "name": "SearchEmailThreads"}]
    return request, _context(database, request), tools


def test_task_note_omits_unchanged_header_and_snapshot_fields_on_turn_two(
    database: sqlite3.Connection,
) -> None:
    from atlas.harness import task_note
    from atlas.harness.task_context import KEEP_WORKING
    from atlas.store.sessions import Message, StoredNote

    request, context, tools = _setup_delta_chat(database)
    cap_turn1 = capability_line({"SearchEmailThreads"}, context)
    note1 = task_note.task_note(
        database,
        request,
        frozen_prompt="",
        tools=tools,
        history=[Message("user", "Draft a renewal note to Acme")],
        skill_note="",
        closing_request=None,
        reminding=False,
        as_of=context.clock(),
        context=context,
    )
    trusted1 = _trusted_state(note1.trusted)
    assert "[CURRENT TASK]" in note1.trusted
    assert KEEP_WORKING in note1.trusted
    assert cap_turn1 in note1.trusted
    assert trusted1["work_area"]["area"] == "finance"
    assert trusted1["auto_review_rules"]["allow_automatically"] == ["Allow updates to Acme"]
    assert trusted1["drafts_off"]
    assert "earlier_user_requests" in trusted1
    assert note1.task_state["connected_now"] == ["dana@acme.io (Google)"]
    assert "saved_campaigns_data" in note1.task_state

    stored_turn1 = Message(
        "user",
        "Draft a renewal note to Acme",
        notes=(StoredNote(evidence=note1.evidence_text(), trusted=note1.trusted),),
    )
    note2 = task_note.task_note(
        database,
        request,
        frozen_prompt="",
        tools=tools,
        history=[stored_turn1, Message("assistant", "Working on it."), Message("user", "Next")],
        skill_note="",
        closing_request=None,
        reminding=False,
        as_of=context.clock(),
        context=context,
    )
    trusted2 = _trusted_state(note2.trusted)
    assert "[CURRENT TASK]" in note2.trusted
    assert KEEP_WORKING not in note2.trusted
    assert cap_turn1 not in note2.trusted
    for unchanged in ("work_area", "auto_review_rules", "drafts_off", "earlier_user_requests"):
        assert unchanged not in trusted2
    for unchanged_ev in ("connected_now", "saved_campaigns_data"):
        assert unchanged_ev not in note2.task_state
    for dynamic_trusted in ("task_id", "origin", "status", "wait_reason", "user_directions"):
        assert dynamic_trusted in trusted2
    for dynamic_ev in ("now", "todos", "recorded_steps", "action_cards", "child_outcomes"):
        assert dynamic_ev in note2.task_state


def test_task_note_reemits_delta_fields_on_change_and_after_compaction(
    database: sqlite3.Connection,
) -> None:
    from atlas.harness import task_note
    from atlas.harness.task_context import KEEP_WORKING
    from atlas.store import auto_review_rules, chat_areas
    from atlas.store.sessions import Message, StoredNote

    request, context, tools = _setup_delta_chat(database)
    note1 = task_note.task_note(
        database,
        request,
        frozen_prompt="",
        tools=tools,
        history=[Message("user", "Draft a renewal note to Acme")],
        skill_note="",
        closing_request=None,
        reminding=False,
        as_of=context.clock(),
        context=context,
    )
    stored_turn1 = Message(
        "user",
        "Draft a renewal note to Acme",
        notes=(StoredNote(evidence=note1.evidence_text(), trusted=note1.trusted),),
    )
    save_connection(
        database, provider="slack", address="acme-slack", name="Acme Slack", scopes=(), now=NOW + 10
    )
    chat_areas.choose(database, request.session_id, "sales")
    auto_review_rules.add_rule(
        database, "Ask before emailing Globex", "ask_first", "settings", now=NOW + 10
    )
    tools_turn2: list[dict[str, object]] = [
        {"type": "function", "name": "SearchEmailThreads"},
        {"type": "function", "name": "SearchSlack"},
    ]
    cap_turn2 = capability_line({"SearchEmailThreads", "SearchSlack"}, context)
    note2 = task_note.task_note(
        database,
        request,
        frozen_prompt="",
        tools=tools_turn2,
        history=[stored_turn1, Message("assistant", "Working."), Message("user", "Check Slack")],
        skill_note="",
        closing_request=None,
        reminding=False,
        as_of=context.clock(),
        context=context,
    )
    trusted2 = _trusted_state(note2.trusted)
    assert KEEP_WORKING not in note2.trusted
    assert cap_turn2 in note2.trusted
    assert note2.task_state["connected_now"] == ["dana@acme.io (Google)", "acme-slack (Slack)"]
    assert trusted2["work_area"]["area"] == "sales"
    assert trusted2["auto_review_rules"]["ask_first"] == ["Ask before emailing Globex"]
    assert "drafts_off" not in trusted2
    assert "earlier_user_requests" not in trusted2
    assert "saved_campaigns_data" not in note2.task_state

    note3 = task_note.task_note(
        database,
        request,
        frozen_prompt="",
        tools=tools_turn2,
        history=[Message("user", "Summary.", summary=True), Message("user", "Continue")],
        skill_note="",
        closing_request=None,
        reminding=False,
        as_of=context.clock(),
        context=context,
    )
    trusted3 = _trusted_state(note3.trusted)
    assert KEEP_WORKING in note3.trusted
    assert cap_turn2 in note3.trusted
    assert note3.task_state["connected_now"] == ["dana@acme.io (Google)", "acme-slack (Slack)"]
    assert trusted3["work_area"]["area"] == "sales"
    assert trusted3["drafts_off"]
    assert "earlier_user_requests" in trusted3
    assert "saved_campaigns_data" in note3.task_state


def test_task_note_delta_omits_unchanged_standing_purpose_and_dismissed_cards(
    database: sqlite3.Connection,
) -> None:
    from atlas.harness import task_note
    from atlas.store.sessions import Message, StoredNote

    _dismissed_by_the_user(database, "kush@brace.so", "1a154a40455a5fa8", NOW - 120)
    wake_up = woken(database, "Acme moved to Negotiation")
    context = _context(database, wake_up)

    note1 = task_note.task_note(
        database,
        wake_up,
        frozen_prompt="",
        tools=[],
        history=[Message("user", "Wake up")],
        skill_note="",
        closing_request=None,
        reminding=False,
        as_of=context.clock(),
        context=context,
    )
    assert _trusted_state(note1.trusted)["standing_purpose"] == STANDING_PURPOSE
    assert len(cast(list[object], note1.task_state["dismissed_cards"])) == 1

    history2 = [
        Message(
            "user",
            "Wake up",
            notes=(StoredNote(evidence=note1.evidence_text(), trusted=note1.trusted),),
        ),
        Message("user", "Follow-up"),
    ]
    note2 = task_note.task_note(
        database,
        wake_up,
        frozen_prompt="",
        tools=[],
        history=history2,
        skill_note="",
        closing_request=None,
        reminding=False,
        as_of=context.clock(),
        context=context,
    )
    assert "standing_purpose" not in _trusted_state(note2.trusted)
    assert "dismissed_cards" not in note2.task_state

    _dismissed_by_the_user(database, "lee@globex.io", "1b22", NOW - 60)
    note3 = task_note.task_note(
        database,
        wake_up,
        frozen_prompt="",
        tools=[],
        history=[
            *history2[:-1],
            Message(
                "user",
                "Follow-up",
                notes=(StoredNote(evidence=note2.evidence_text(), trusted=note2.trusted),),
            ),
            Message("user", "Another check"),
        ],
        skill_note="",
        closing_request=None,
        reminding=False,
        as_of=context.clock(),
        context=context,
    )
    assert "standing_purpose" not in _trusted_state(note3.trusted)
    assert len(cast(list[object], note3.task_state["dismissed_cards"])) == 2


def test_task_note_emits_null_when_conditional_delta_field_clears_and_reemits_when_set_again(
    database: sqlite3.Connection,
) -> None:
    from atlas.harness import task_note
    from atlas.store import chat_areas
    from atlas.store.sessions import Message, StoredNote

    request = asked(database, "Track finance renewals")
    chat_areas.choose(database, request.session_id, "finance")
    context = _context(database, request)

    def _run_note(history: list[Message]) -> task_note.ContextNote:
        return task_note.task_note(
            database,
            request,
            frozen_prompt="",
            tools=[],
            history=history,
            skill_note="",
            closing_request=None,
            reminding=False,
            as_of=context.clock(),
            context=context,
        )

    note1 = _run_note([Message("user", "Turn 1")])
    assert _trusted_state(note1.trusted)["work_area"]["area"] == "finance"

    msg1 = Message(
        "user",
        "Turn 1",
        notes=(StoredNote(evidence=note1.evidence_text(), trusted=note1.trusted),),
    )
    note2 = _run_note([msg1, Message("user", "Turn 2")])
    assert "work_area" not in _trusted_state(note2.trusted)

    chat_areas.choose(database, request.session_id, None)
    msg2 = Message(
        "user",
        "Turn 2",
        notes=(StoredNote(evidence=note2.evidence_text(), trusted=note2.trusted),),
    )
    note3 = _run_note([msg1, msg2, Message("user", "Turn 3")])
    trusted3 = _trusted_state(note3.trusted)
    assert "work_area" in trusted3 and trusted3["work_area"] is None

    msg3 = Message(
        "user",
        "Turn 3",
        notes=(StoredNote(evidence=note3.evidence_text(), trusted=note3.trusted),),
    )
    note4 = _run_note([msg1, msg2, msg3, Message("user", "Turn 4")])
    assert "work_area" not in _trusted_state(note4.trusted)

    chat_areas.choose(database, request.session_id, "finance")
    msg4 = Message(
        "user",
        "Turn 4",
        notes=(StoredNote(evidence=note4.evidence_text(), trusted=note4.trusted),),
    )
    note5 = _run_note([msg1, msg2, msg3, msg4, Message("user", "Turn 5")])
    assert _trusted_state(note5.trusted)["work_area"]["area"] == "finance"
