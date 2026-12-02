"""A send goes once, for every send kind (.scratch/one-send-one-key/issues/03): work the user's
own words didn't start that makes again a send Atlas already made (of the same kind, from the same
account, to the same people or place, on the same thread, with the same words, answering the same
thing), still waiting or gone in the last day, repeats that card and its own is forgotten unseen.
Asked at the action decision's interface (`decide_card`), with an in-memory database."""

import asyncio
import json
import sqlite3
import uuid
from datetime import UTC, datetime

import pytest

from atlas.memory.store import MemoryStore
from atlas.store import action_reviews, approvals, routines, sessions, tasks, trail_cards
from atlas.store.approvals import Card, create_card
from atlas.tools.action_decision.carry_out import carry_out
from atlas.tools.action_decision.decision import CardDecision, Repeats, WaitsOnCard, Withdraws
from atlas.tools.action_decision.when_a_card_is_made import decide_card
from atlas.tools.registry import JsonObject, ToolContext

NOW = 1794111780.0
HOUR = 3600.0
PROPOSED = json.dumps({"approval_id": "<its card>", "message": "Ready for the user's yes."})
DANA = "+15551234567"

TEXT: JsonObject = {
    "chat_id": "42",
    "to": DANA,
    "service": "iMessage",
    "conversation": "Dana Lee",
    "group": False,
    "people": [DANA],
    "replying_to": None,
    "text": "Running ten minutes late.",
    "files": [],
}
# A DM not yet opened: Slack gives its conversation an id once the first message opens it.
SLACK_DM: JsonObject = {
    "workspace": "Northwind",
    "destination": {"channel_id": None, "label": "Dana Lee", "kind": "dm", "members": 2},
    "thread": None,
    "text": "The deck is in the shared folder.",
    "people": [],
    "channels": [],
    "files": [],
}
SLACK_POST: JsonObject = {
    **SLACK_DM,
    "destination": {"channel_id": "C1", "label": "#deals", "kind": "channel", "members": 12},
}
INVITE: JsonObject = {
    "action": "create",
    "calendar_id": "maya@northwind.io",
    "event_id": None,
    "changed": ["attendees", "end", "start", "title"],
    "title": "Pilot kickoff",
    "start": "2026-11-12T15:00:00+05:30",
    "end": "2026-11-12T15:30:00+05:30",
    "attendees": ["dana@acme.com"],
    "location": "",
    "description": "",
    "notify": True,
    "day": [],
}
EMAIL: JsonObject = {
    "to": ["dana@acme.com"],
    "cc": [],
    "bcc": [],
    "subject": "Pilot",
    "body": "Shall we start Monday?",
    "thread_id": None,
    "attachments": [],
    "replying_to": None,
}


def _later(payload: JsonObject) -> JsonObject:
    """`payload` as a later run reads around it once the first send went: the Slack conversation
    has its id and one more member, the invite's day has its event."""
    if "destination" in payload:
        destination = payload["destination"]
        return {**payload, "destination": {**destination, "channel_id": "D9", "members": 13}}
    if "day" in payload:
        return {**payload, "day": [{"title": "Pilot kickoff"}]}
    return payload


SENDS = [
    pytest.param("imessage.send", TEXT, id="a text"),
    pytest.param("slack.send", SLACK_DM, id="a Slack DM"),
    pytest.param("slack.send", SLACK_POST, id="a Slack post in a channel"),
    pytest.param("calendar.change", INVITE, id="an invite"),
    pytest.param("email.send", EMAIL, id="a new email"),
]


@pytest.fixture
def database(database_in_memory: sqlite3.Connection) -> sqlite3.Connection:
    return database_in_memory


def _context(
    database: sqlite3.Connection,
    trigger: str = "event",
    *,
    at: float,
    routine: tuple[str, str] | None = None,
) -> ToolContext:
    """A call in a fresh run: a Wake-up nobody asked for (`event`), the user's chat (`chat`), or
    with `routine` (its id and the occurrence it ran for) a run of that routine (`job`)."""
    session = uuid.uuid4().hex
    sessions.create_session(
        database, session, source="chat" if trigger == "chat" else "job", model="m", now=at
    )
    message = sessions.add_message(database, session, sessions.Message("user", "Go"), now=at)
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Go",
        trigger=trigger,
        toolset="chat" if trigger == "chat" else "first_discovery",
        owner="runner",
        now=at,
    )
    if routine is not None:
        database.execute(
            "INSERT INTO routine_runs (routine_id,task_id,scheduled_at,occurrence)"
            " VALUES (?,?,?,?)",
            (routine[0], task.id, at, routine[1]),
        )
    return ToolContext(
        session_id=session,
        memory=MemoryStore(),
        database=database,
        trigger=trigger,
        clock=lambda: datetime.fromtimestamp(at, UTC),
        tool_call_id="call-1",
        task=task,
    )


def _proposed(
    context: ToolContext, kind: str, payload: JsonObject, *, account: str = "maya"
) -> Card:
    return create_card(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        connection_id=f"{kind}-{account}",
        account="maya@northwind.io",
        kind=kind,  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values as plain strings
        payload=payload,
        summary=f"{kind} to Dana",
        now=context.clock().timestamp(),
    )


def _sent(
    database: sqlite3.Connection,
    kind: str,
    payload: JsonObject,
    *,
    at: float = NOW - HOUR,
    status: str = "sent",
    edited: JsonObject | None = None,
    routine: tuple[str, str] | None = None,
) -> Card:
    """A send an earlier run made (of `routine`, its id and occurrence), which went at `at` (with
    the user's `edited` payload), bound to its run as the action decision binds every card."""
    context = _context(database, "job" if routine else "event", at=at, routine=routine)
    card = _proposed(context, kind, payload)
    assert context.task is not None
    action_reviews.bind(database, card.id, context.task)
    approvals.start_sending(database, card.id, edited or payload, now=at)
    if status != "sending":
        approvals.finish(database, card.id, status)  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values as plain strings
    return card


def _decide(card: Card, context: ToolContext) -> CardDecision:
    return asyncio.run(decide_card(card, PROPOSED, context))


@pytest.mark.parametrize(("kind", "payload"), SENDS)
def test_a_send_atlas_made_again_repeats_the_one_that_went(
    database: sqlite3.Connection, kind: str, payload: JsonObject
) -> None:
    first = _sent(database, kind, payload)
    context = _context(database, at=NOW)
    again = _proposed(context, kind, _later(payload))

    decision = _decide(again, context)

    assert isinstance(decision, Repeats) and decision.withdraws == Withdraws(again, unseen=True)
    said = json.loads(asyncio.run(carry_out(decision, PROPOSED, context)))
    # The run, and the step its work keeps, name the send it repeats and that it went.
    assert said["message"] == f"Already done: “{kind} to Dana” went, so it wasn't sent again."
    assert said["repeats"] == first.id
    # Forgotten unseen: nothing lists it, not even as withdrawn.
    assert approvals.find_card(database, again.id) is None
    # What Atlas did keeps the trace on the send that went: it wasn't sent again.
    [went] = [e for e in trail_cards.decided_cards(database) if e.id == f"card:{first.id}"]
    assert went.detail == "Atlas didn't send it again later."


def test_a_repeat_kept_twice_by_one_run_is_one_and_two_runs_are_two(
    database: sqlite3.Connection,
) -> None:
    first = _sent(database, "imessage.send", TEXT)

    def _again(context: ToolContext) -> None:
        again = _proposed(context, "imessage.send", TEXT)
        decision = _decide(again, context)
        asyncio.run(carry_out(decision, PROPOSED, context))

    def _detail() -> str | None:
        [went] = [e for e in trail_cards.decided_cards(database) if e.id == f"card:{first.id}"]
        return went.detail

    one = _context(database, at=NOW)
    _again(one)
    # Its step replayed: the same run carries out the same answer again.
    _again(one)
    assert _detail() == "Atlas didn't send it again later."
    _again(_context(database, at=NOW + 60))
    assert _detail() == "Atlas didn't send it again later (2 times)."


@pytest.mark.parametrize(
    ("status", "told"),
    [
        ("sending", "Already under way: “imessage.send to Dana” is going"),
        ("unknown", "Already tried: Atlas can't tell whether “imessage.send to Dana” went"),
    ],
)
def test_a_send_on_its_way_or_not_known_to_have_gone_is_repeated_too(
    database: sqlite3.Connection, status: str, told: str
) -> None:
    _sent(database, "imessage.send", TEXT, status=status)
    context = _context(database, at=NOW)
    again = _proposed(context, "imessage.send", TEXT)

    decision = _decide(again, context)

    assert isinstance(decision, Repeats) and decision.status == status
    assert json.loads(decision.output)["message"] == f"{told}, so it wasn't sent again."


def test_a_second_card_for_a_send_still_waiting_repeats_it(database: sqlite3.Connection) -> None:
    _proposed(_context(database, at=NOW - 3 * 86400), "slack.send", SLACK_DM)
    context = _context(database, at=NOW)
    again = _proposed(context, "slack.send", SLACK_DM)

    decision = _decide(again, context)

    assert isinstance(decision, Repeats) and decision.status == "pending"
    assert json.loads(decision.output)["message"] == (
        "Already prepared: “slack.send to Dana” waits for your yes, so no second one was made."
    )


def test_what_atlas_proposed_before_the_user_edited_it_is_still_a_repeat(
    database: sqlite3.Connection,
) -> None:
    _sent(database, "imessage.send", TEXT, edited={**TEXT, "text": "Running late, sorry!"})
    context = _context(database, at=NOW)
    again = _proposed(context, "imessage.send", TEXT)

    assert isinstance(_decide(again, context), Repeats)


@pytest.mark.parametrize(
    ("kind", "different"),
    [
        pytest.param("imessage.send", {"text": "On my way."}, id="other words"),
        pytest.param(
            "imessage.send", {"to": "+15550000002", "people": ["+15550000002"]}, id="another person"
        ),
        pytest.param(
            "imessage.send",
            {"replying_to": {"sender": DANA, "text": "Where are you?"}},
            id="answering a newer text",
        ),
        pytest.param(
            "slack.send",
            {"destination": {**SLACK_DM["destination"], "label": "Sam Ortiz"}},
            id="another DM",
        ),
        pytest.param(
            "slack.send",
            {"replying_to": {"message_id": "D9:1791558060.000100"}},
            id="answering a newer Slack message",
        ),
        pytest.param(
            "slack.send",
            {"thread": {"thread_ts": "1700000000.1"}, "destination": SLACK_POST["destination"]},
            id="a thread under the post",
        ),
        pytest.param(
            "calendar.change", {"action": "cancel", "event_id": "e1"}, id="cancelling that invite"
        ),
        pytest.param("email.send", {"body": "Shall we start Tuesday?"}, id="another email"),
    ],
)
def test_a_different_send_waits_for_the_user(
    database: sqlite3.Connection, kind: str, different: JsonObject
) -> None:
    first = {"imessage.send": TEXT, "slack.send": SLACK_DM, "calendar.change": INVITE}
    payload = first.get(kind, EMAIL)
    _sent(database, kind, payload)
    context = _context(database, at=NOW)
    again = _proposed(context, kind, {**payload, **different})

    assert _decide(again, context) == WaitsOnCard(PROPOSED, again.id)


def test_a_send_that_went_more_than_a_day_ago_may_go_again(database: sqlite3.Connection) -> None:
    _sent(database, "imessage.send", TEXT, at=NOW - 25 * HOUR)
    context = _context(database, at=NOW)
    again = _proposed(context, "imessage.send", TEXT)

    assert _decide(again, context) == WaitsOnCard(PROPOSED, again.id)


def test_a_send_that_failed_may_be_tried_again(database: sqlite3.Connection) -> None:
    _sent(database, "imessage.send", TEXT, status="failed")
    context = _context(database, at=NOW)
    again = _proposed(context, "imessage.send", TEXT)

    assert _decide(again, context) == WaitsOnCard(PROPOSED, again.id)


def test_the_same_send_from_another_account_is_another_send(database: sqlite3.Connection) -> None:
    _sent(database, "email.send", EMAIL)
    context = _context(database, at=NOW)
    again = _proposed(context, "email.send", EMAIL, account="maya-work")

    assert _decide(again, context) == WaitsOnCard(PROPOSED, again.id)


def test_the_users_own_request_may_send_it_again(database: sqlite3.Connection) -> None:
    _sent(database, "imessage.send", TEXT)
    context = _context(database, "chat", at=NOW)
    again = _proposed(context, "imessage.send", TEXT)

    assert _decide(again, context) == WaitsOnCard(PROPOSED, again.id)


def test_an_email_reply_that_went_repeats_though_its_thread_grew_by_it(
    database: sqlite3.Connection,
) -> None:
    answering = {"message_id": "m-7", "sender": "dana@acme.com", "subject": "Pilot"}
    reply = {**EMAIL, "thread_id": "t-1", "replying_to": {**answering, "messages": 3}}
    _sent(database, "email.send", reply)
    context = _context(database, at=NOW)
    # The thread now holds the reply that went too; it still answers Dana's email.
    again = _proposed(context, "email.send", {**reply, "replying_to": {**answering, "messages": 4}})

    assert isinstance(_decide(again, context), Repeats)


COMMENT: JsonObject = {
    "tool": "CreateLinearComment",
    "arguments": {"fields": {"issueId": "i-1", "body": "Shipped in 2.4."}},
    "evidence": {"read": "the issue as the first run read it"},
    "device_id": None,
    "context": [],
    "names": {},
}


def test_a_held_comment_repeats_the_same_call_whatever_it_read_around_it(
    database: sqlite3.Connection,
) -> None:
    _sent(database, "tool.action", COMMENT)
    context = _context(database, at=NOW)
    again = _proposed(
        context, "tool.action", {**COMMENT, "evidence": {"read": "the issue a run later"}}
    )

    assert isinstance(_decide(again, context), Repeats)


def _routine(database: sqlite3.Connection, *, made_by_atlas: bool = False) -> str:
    """A daily routine posting a fixed message: the user's, or one Atlas made to follow up."""
    routine = routines.save(
        database,
        routine_id=None,
        name="Stand-up",
        instruction="Post Stand-up in 10 to #deals",
        schedule="0 9 * * *",
        timezone="UTC",
        enabled=True,
        next_at=NOW,
        now=NOW - 3 * 86400,
    )
    if made_by_atlas:
        routines.made_by_atlas(database, routine.id, "atlas_initiated", "a-wake-up")
    return routine.id


def test_a_routines_scheduled_runs_each_send_its_fixed_message(
    database: sqlite3.Connection,
) -> None:
    routine = _routine(database)
    _sent(database, "slack.send", SLACK_POST, routine=(routine, f"scheduled:{NOW - 86000}"))
    context = _context(database, "job", at=NOW, routine=(routine, f"scheduled:{NOW}"))
    today = _proposed(context, "slack.send", SLACK_POST)

    assert _decide(today, context) == WaitsOnCard(PROPOSED, today.id)


def test_a_follow_up_atlas_scheduled_sends_its_message_on_each_of_its_runs(
    database: sqlite3.Connection,
) -> None:
    routine = _routine(database, made_by_atlas=True)
    _sent(database, "slack.send", SLACK_POST, routine=(routine, f"scheduled:{NOW - 86000}"))
    context = _context(database, "job", at=NOW, routine=(routine, f"scheduled:{NOW}"))
    again = _proposed(context, "slack.send", SLACK_POST)

    assert _decide(again, context) == WaitsOnCard(PROPOSED, again.id)


def test_a_routine_an_event_starts_posts_on_each_event_the_same_day(
    database: sqlite3.Connection,
) -> None:
    routine = _routine(database)
    _sent(database, "slack.send", SLACK_POST, routine=(routine, "observation:first"))
    context = _context(database, "job", at=NOW, routine=(routine, "observation:second"))
    again = _proposed(context, "slack.send", SLACK_POST)

    assert _decide(again, context) == WaitsOnCard(PROPOSED, again.id)


def test_a_routines_run_repeats_a_send_a_wake_up_made(database: sqlite3.Connection) -> None:
    routine = _routine(database)
    _sent(database, "slack.send", SLACK_POST)
    context = _context(database, "job", at=NOW, routine=(routine, f"scheduled:{NOW}"))
    again = _proposed(context, "slack.send", SLACK_POST)

    assert isinstance(_decide(again, context), Repeats)


def test_a_run_whose_routine_is_gone_stays_careful(database: sqlite3.Connection) -> None:
    routine = _routine(database)
    _sent(database, "slack.send", SLACK_POST, routine=(routine, f"scheduled:{NOW - 86000}"))
    context = _context(database, "job", at=NOW, routine=(routine, f"scheduled:{NOW}"))
    database.execute("PRAGMA foreign_keys=OFF")
    database.execute("DELETE FROM routines WHERE id=?", (routine,))
    database.execute("PRAGMA foreign_keys=ON")
    again = _proposed(context, "slack.send", SLACK_POST)

    assert isinstance(_decide(again, context), Repeats)


def test_the_users_run_now_is_their_ask_and_sends_again(database: sqlite3.Connection) -> None:
    routine = _routine(database)
    _sent(database, "slack.send", SLACK_POST, routine=(routine, f"scheduled:{NOW - HOUR}"))
    context = _context(database, "job", at=NOW, routine=(routine, "manual:pressed"))
    again = _proposed(context, "slack.send", SLACK_POST)

    assert _decide(again, context) == WaitsOnCard(PROPOSED, again.id)
