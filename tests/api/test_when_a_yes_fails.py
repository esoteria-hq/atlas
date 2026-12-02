"""When a yes fails (.scratch/proactivity-lessons/spec.md, "When a yes fails"): the user approved a
card of work Atlas started itself, on its Open item, and its action didn't go. The item keeps the
yes and what came of it on its Decisions asked line, and the next move is Atlas's: its Next check
comes soon and outlasts the run the failure woke. A send code can tell went or not is tried once
more by itself after a while, on the engine's clock, never one that can't be told; a second
failure leaves the card's Try again and says so on the item. A chat's card, a routine's and one of
the user's own work are left as they were."""

import uuid
from collections.abc import Generator
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
from typing import Literal

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from atlas.store import (
    action_reviews,
    approvals,
    failed_cards,
    failed_yeses,
    observations,
    open_items,
    open_items_file,
    sessions,
    tasks,
)
from atlas.store.db import connect, transaction
from tests.api.document_records import routine
from tests.api.google_accounts import connect_google
from tests.api.rep_client import browser_beside, rep_client
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import quiet_for, until

ACCOUNT = "rep@acme.example"  # allow-word: rep - the fake Google account's address
MARTY = "marty@pylon.example"
# The email thread with Marty the Open item cites.
THREAD = "marty-thread"
# Atlas tries a failed send once more this long after it failed, on the engine's clock.
WAIT = timedelta(minutes=15)

EMAIL: dict[str, object] = {
    "to": [MARTY],
    "cc": [],
    "bcc": [],
    "attachments": [],
    "subject": "Re: Acme demo",
    "body": "Marty,\n\nCould we do Friday at 09:00 or Monday at 10:00 Pacific?",
}

type Origin = Literal["atlas", "user", "routine", "chat"]


def _invite(starts: datetime) -> dict[str, object]:
    """A new half-hour demo with Marty from `starts`, as EditCalendarEvent's card shows it."""
    return {
        "action": "create",
        "calendar_id": ACCOUNT,
        "event_id": None,
        "changed": ["attendees", "end", "start", "title"],
        "add_meet": False,
        "response": None,
        "title": "Pylon demo",
        "start": starts.isoformat(),
        "end": (starts + timedelta(minutes=30)).isoformat(),
        "attendees": [MARTY],
        "location": "",
        "description": "",
        "zone": "UTC",
        "other_zone": None,
    }


def a_draft(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    clock: MovableClock,
    origin: Origin,
    *,
    invite_at: datetime | None = None,
) -> tuple[str, str, str]:
    """A reply to Marty waiting for the user's yes, sent from the connected Gmail, its work waiting
    on it: Atlas's own check of an Open item (`atlas`), work the user asked for on that item
    (`user`), a routine's run on it (`routine`) or a chat's turn (`chat`, with no item card).
    With `invite_at`, an invite to Marty for a demo starting then, on the connected calendar, in
    its place. (work, draft, item)."""
    connection = connect_google(rpc, browser, fake_google, ACCOUNT)
    config.save_rep_timezone("UTC")
    now = clock.now.timestamp()
    routine_id = routine("Pipeline review", clock.now) if origin == "routine" else None
    with closing(connect()) as database, transaction(database):
        item = open_items.add(
            database,
            {
                "goal_key": f"marty-demo-{uuid.uuid4().hex}",
                "text": "Book the Pylon demo with Marty",
                "done_when": "A demo time is confirmed",
                "waiting_on": "user",
                "check_at": None,
                "source_refs": [
                    {"source": "mail.thread", "connection_id": connection, "resource": THREAD}
                ],
            },
            evidence="Marty asked for times.",
            task_id="",
            now=now,
        ).id
        source = "chat" if origin == "chat" else "job"
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source=source, model="gpt", now=now)
        message = sessions.add_message(
            database, session, sessions.Message("user", "Times for Marty"), now=now
        )
        task = tasks.begin(
            database,
            session_id=session,
            message_id=message,
            instruction="Times for Marty",
            trigger=source,
            toolset="chat" if origin == "chat" else "proactive",
            owner="atlas",
            now=now,
        )
        if origin != "chat":
            database.execute(
                "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
                "origin_id,visible,shown_at,open_item_id) VALUES(?,?,'Two times for Marty',?,?,"
                "'o',1,?,?)",
                (
                    task.id,
                    routine_id,
                    now,
                    {"atlas": "check", "user": "rep", "routine": "routine"}[origin],
                    now,
                    item,
                ),
            )
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason='approval' WHERE id=?", (task.id,)
        )
        draft = approvals.create_card(
            database,
            session_id=session,
            tool_call_id=f"draft-{task.id}",
            connection_id=connection,
            account=ACCOUNT,
            kind="email.send" if invite_at is None else "calendar.change",
            payload=EMAIL if invite_at is None else _invite(invite_at),
            summary=f"Email to {MARTY}: Re: Acme demo"
            if invite_at is None
            else f"Invite {MARTY}: Pylon demo",
            now=now,
        )
        action_reviews.bind(database, draft.id, task)
    return task.id, draft.id, item


def send(rpc: Rpc, draft: str) -> None:
    rpc.call("approval.decide", {"approval_id": draft, "decision": "approve", "by": "pressed"})


def status(draft: str) -> str:
    with closing(connect()) as database:
        found = approvals.find_card(database, draft)
    assert found is not None
    return found.status


def still_failed(draft: str) -> bool:
    with closing(connect()) as database:
        return bool(failed_cards.stuck(database, [draft]))


def decisions_asked(item: str, clock: MovableClock) -> str:
    """The item's Decisions asked line, as OPEN_ITEMS.md shows it."""
    with closing(connect()) as database:
        block = open_items_file.block_of(database, item, now=clock.now.timestamp())
    assert block is not None
    return next(
        line.removeprefix("- Decisions asked: ")
        for line in block.splitlines()
        if line.startswith("- Decisions asked: ")
    )


def noted(item: str, clock: MovableClock, words: str) -> str:
    """The item's Decisions asked line once it says `words`; '' before."""
    line = decisions_asked(item, clock)
    return line if words in line else ""


def the_item(item: str) -> open_items.Item:
    with closing(connect()) as database:
        found = open_items.get(database, item)
    assert found is not None
    return found


def kept(draft: str) -> failed_yeses.FailedYes:
    with closing(connect()) as database:
        found = failed_yeses.find(database, draft)
    assert found is not None
    return found


@contextmanager
def engine(
    fake_openai: FakeOpenAI, fake_google: FakeGoogle, clock: MovableClock
) -> Generator[tuple[Rpc, TestClient]]:
    """An engine on the test's profile, stopped as the block ends, as a restart stops it."""
    app = create_app(
        openai=fake_openai.client(),
        clock=clock,
        providers=Providers(fake_google.provider()),
        run_briefs=False,
        restart_within=0,
    )
    with (
        rep_client(app) as client,
        browser_beside(client) as browser,
        client.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket), browser


def ended(task_id: str) -> bool:
    with closing(connect()) as database:
        found = tasks.find(database, task_id)
    return found is not None and found.status in ("completed", "failed")


def test_a_yes_that_fails_is_kept_on_its_item_and_atlas_looks_again_soon(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    work, draft, item = a_draft(rpc, browser, fake_google, clock, "atlas")
    fake_google.send_refusals.refuse_next_to(MARTY, 400)
    approved = clock.now

    send(rpc, draft)

    until(lambda: status(draft) == "failed")
    # The failure woke the work waiting on the card, and its end leaves the check in place.
    until(lambda: ended(work))
    line = until(lambda: noted(item, clock, "didn't go"))
    assert f'"Email to {MARTY}: Re: Acme demo"' in line
    assert f"answered: yes, {approved:%d %b %H:%M}" in line
    assert "Google answered with an error (400)" in line
    found = the_item(item)
    assert found.waiting_on == "atlas"
    assert found.check_at is not None
    assert approved.timestamp() < found.check_at <= (approved + WAIT * 2).timestamp()


def test_atlas_tries_it_once_more_after_a_while_and_a_try_that_goes_ends_sent(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    _, draft, item = a_draft(rpc, browser, fake_google, clock, "atlas")
    fake_google.send_refusals.refuse_next_to(MARTY, 400)
    send(rpc, draft)
    until(lambda: "didn't go" in decisions_asked(item, clock))

    clock.now += WAIT - timedelta(minutes=1)
    assert quiet_for(1.0, lambda: status(draft) != "failed")

    clock.now += timedelta(minutes=2)
    until(lambda: status(draft) == "sent")
    assert [each.message["To"] for each in fake_google.sent(ACCOUNT)] == [MARTY]
    until(lambda: "and it went" in decisions_asked(item, clock))
    # The card reads sent, and its row says it went on Atlas's own try.
    tried = kept(draft)
    assert (tried.retry, tried.retried_at is not None) == ("went", True)


def test_a_restart_between_the_failure_and_atlas_s_try_tries_it_once(
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
) -> None:
    with engine(fake_openai, fake_google, clock) as (rpc, browser):
        _, draft, item = a_draft(rpc, browser, fake_google, clock, "atlas")
        fake_google.send_refusals.refuse_next_to(MARTY, 400)
        send(rpc, draft)
        until(lambda: "didn't go" in decisions_asked(item, clock))

    clock.now += WAIT + timedelta(minutes=1)
    with engine(fake_openai, fake_google, clock):
        until(lambda: status(draft) == "sent")

    clock.now += WAIT * 4
    with engine(fake_openai, fake_google, clock):
        assert quiet_for(1.5, lambda: len(fake_google.sent(ACCOUNT)) > 1)
    assert len(fake_google.sent(ACCOUNT)) == 1
    assert kept(draft).retry == "went"


def test_a_try_that_fails_again_keeps_try_again_and_says_so_once(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    _, draft, item = a_draft(rpc, browser, fake_google, clock, "atlas")
    fake_google.refuse_gmail(ACCOUNT, 400)
    send(rpc, draft)
    until(lambda: "didn't go" in decisions_asked(item, clock))

    clock.now += WAIT + timedelta(minutes=1)

    line = until(lambda: noted(item, clock, "didn't go again"))
    assert "Try again" in line
    assert still_failed(draft)
    found = the_item(item)
    assert found.check_at is not None and found.check_at > clock.now.timestamp()
    # Once only: with Gmail answering again, nothing goes until the user's own Try again.
    fake_google.heal_gmail(ACCOUNT)
    clock.now += WAIT * 4
    assert quiet_for(1.5, lambda: status(draft) != "failed")
    assert fake_google.sent(ACCOUNT) == []


def test_a_send_atlas_cant_tell_went_is_never_tried_again_by_itself(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    _, draft, item = a_draft(rpc, browser, fake_google, clock, "atlas")
    # Gmail fails on its own side and stays down, so not even a look can tell whether it went.
    fake_google.refuse_gmail(ACCOUNT, 503)
    send(rpc, draft)
    until(lambda: status(draft) == "unknown")

    clock.now += WAIT * 2
    assert quiet_for(1.5, lambda: status(draft) != "unknown")
    assert fake_google.sent(ACCOUNT) == []
    assert "didn't go" not in decisions_asked(item, clock)


type MovedOn = Literal["closed", "paused", "news"]


def moves_on(item: str, draft: str, clock: MovableClock, how: MovedOn) -> None:
    """The item moves on after the yes failed: Atlas closes it, the user's Stop pauses it, or
    Marty writes again on its thread (a change the engine kept, which the Decision model let be)."""
    now = clock.now.timestamp()
    with closing(connect()) as database, transaction(database):
        found = open_items.get(database, item)
        assert found is not None
        if how == "news":
            card = approvals.find_card(database, draft)
            assert card is not None and card.connection_id is not None
            message = uuid.uuid4().hex
            news = observations.Observation(
                "mail.changed",
                card.connection_id,
                message,
                message,
                now,
                {"message": {"thread_id": THREAD, "subject": "Re: Acme demo"}, "from_user": False},
            )
            received = observations.receive(database, news, now)
            database.execute(
                "UPDATE proactive_observations SET stage='cancelled',admitted=1 WHERE id=?",
                (received.id,),
            )
            return
        if how == "closed":
            open_items.change(
                database, item, found.revision, {}, evidence="Marty booked the demo himself.",
                task_id="", now=now, resolution="fulfilled",
            )  # fmt: skip
            return
        open_items.change(
            database, item, found.revision,
            {"monitoring": "paused", "inactive_reason": "The user paused it.", "check_at": None},
            evidence="The user paused it.", task_id="", now=now,
        )  # fmt: skip


@pytest.mark.parametrize("how", ["closed", "paused", "news"])
def test_atlas_doesn_t_try_a_yes_again_once_its_item_moved_on(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock, how: MovedOn
) -> None:
    """Review of PR #475: Marty wrote again, or the item closed or paused, while the failed email
    waited for Atlas's try, and the old email still went 15 minutes later. The next move is the
    item's check's, and the card keeps its Try again for the user."""
    _, draft, item = a_draft(rpc, browser, fake_google, clock, "atlas")
    fake_google.send_refusals.refuse_next_to(MARTY, 400)
    send(rpc, draft)
    until(lambda: "didn't go" in decisions_asked(item, clock))

    clock.now += timedelta(minutes=5)
    moves_on(item, draft, clock, how)
    clock.now += WAIT + timedelta(minutes=1)

    until(lambda: kept(draft).retry in ("went", "failed_again", "not_tried"))
    assert fake_google.sent(ACCOUNT) == []
    assert kept(draft).retry == "not_tried"
    assert still_failed(draft)
    assert "Atlas didn't try it again" in decisions_asked(item, clock)


@pytest.mark.parametrize(("starts_in", "tried"), [(timedelta(minutes=10), False), (WAIT * 8, True)])
def test_atlas_doesn_t_try_an_invite_whose_meeting_began_while_it_waited(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    clock: MovableClock,
    starts_in: timedelta,
    tried: bool,
) -> None:
    """Review of PR #475: an invite to a demo ten minutes off failed, and Atlas's own try 15
    minutes later would invite Marty to a meeting already under way. One still ahead is tried."""
    _, invite, item = a_draft(
        rpc, browser, fake_google, clock, "atlas", invite_at=clock.now + starts_in
    )
    fake_google.calendar(ACCOUNT).refuse_inserts = 403
    send(rpc, invite)
    until(lambda: "didn't go" in decisions_asked(item, clock))
    fake_google.calendar(ACCOUNT).refuse_inserts = None

    clock.now += WAIT + timedelta(minutes=1)

    until(lambda: kept(invite).retry in ("went", "failed_again", "not_tried"))
    if tried:
        assert kept(invite).retry == "went"
        assert len(fake_google.calendar(ACCOUNT).changes) == 1
        return
    assert kept(invite).retry == "not_tried"
    assert fake_google.calendar(ACCOUNT).changes == []
    assert still_failed(invite)
    assert "Atlas didn't try it again: the meeting's time has passed" in decisions_asked(
        item, clock
    )


@pytest.mark.parametrize("origin", ["user", "routine", "chat"])
def test_a_card_of_the_user_s_own_work_a_routine_or_a_chat_is_left_as_it_was(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock, origin: Origin
) -> None:
    _, draft, item = a_draft(rpc, browser, fake_google, clock, origin)
    fake_google.send_refusals.refuse_next_to(MARTY, 400)
    send(rpc, draft)
    until(lambda: status(draft) == "failed")

    clock.now += WAIT * 2
    assert quiet_for(1.5, lambda: status(draft) != "failed")
    assert fake_google.sent(ACCOUNT) == []
    assert decisions_asked(item, clock) == "none"
    assert the_item(item).waiting_on == "user"
