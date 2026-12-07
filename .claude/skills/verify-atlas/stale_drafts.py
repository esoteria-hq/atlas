"""Drafts of Atlas's own work on Needs you that end with their card, and the hourly tidy-up's
choices over them, for `productivity-engine.py` (features/approvals.md, "Drafts end with their
card"). `SCENARIOS` joins the engine fixture's scenarios by name; each takes its `Fixture`. Run
`fixture connect` first: the drafts go from the connected mailbox.

- `stale-drafts` makes seven cards, each on its own Open item with something waiting for the
  user: Phil's reply, whose work was stopped and whose card an older release withdrew without
  letting go of it (the live case of 2026-11-11); Rosa's reply, whose work was stopped but whose
  card still shows; Gwen's reply, useful for two more minutes; Marty's, useful for three hours;
  Olivia's, offering a time 17 minutes away; Dana's, quoting $12,000 for a deal now at $14,000;
  and Ivan's held CRM change, whose work was stopped. It answers each card's and its approval
  card's id.
- `tidy-up` runs one hourly tidy-up now. Its model asks to redo Olivia's card with new times, as
  the live tidy-up did every hour on 2026-11-09; withdraws Rosa's card; and, for Dana's price,
  withdraws her card saying what changed and starts a Wake-up for her item afresh, which drafts
  the corrected reply."""

import json
import time
import uuid
from contextlib import closing
from typing import Any, Protocol

from atlas import config
from atlas.api import tidy_up
from atlas.store import (
    action_reviews,
    approvals,
    card_moments,
    connections,
    execution_attention,
    open_items,
    open_items_cleanup,
    sessions,
    tasks,
)
from atlas.store.db import connect, transaction
from tests.api.tidy_ups import tidying
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.google_data import Mail
from tests.fakes.side_calls import is_side_call

ADDRESS = "rep@verification.example"  # allow-word: rep
# Why the tidy-up finds Olivia's card out of date, in its words: only the clock moved.
STALE = "The reply offers today at 16:00, which is now 17 minutes away."
# Why it finds Dana's out of date: her deal's price changed in the CRM.
PRICE = "The reply quotes $12,000, and Dana's deal in HubSpot now says $14,000."
ROSA_DONE = "Rosa signed the renewal herself on Monday."
OLIVIA_THREAD = "olivia-thread"
DANA_THREAD = "dana-thread"
# The tidy-up runs only when a scenario asks (`tidy_up_on_demand`).
_ASKED: list[bool] = []
_ITEMS: dict[str, str] = {}
_CARDS: dict[str, str] = {}


class Drafts(Protocol):
    """What these scenarios use of the engine fixture."""

    model: FakeOpenAI
    google: FakeGoogle


def tidy_up_on_demand() -> None:
    """The fixture's hourly tidy-up runs only when `tidy-up` asks, at once, never on the hour.
    The engine runs its tidy-up at its first pass and then once an hour, the hour kept on the
    running `TidyUp` itself, and no setting moves it: in this fixture the first pass comes before
    `stale-drafts` has seeded anything, so it finds nothing on Home, and the next would be an
    hour away. Atlas has no reason to run the tidy-up on demand, so the fixture holds every pass
    until asked rather than the engine growing a setting only a fixture uses. Only the fixture
    engine's own process (`app_factory`) calls it: a test building a Fixture keeps the engine's."""
    hourly = tidy_up.TidyUp.tick

    def tick(self: tidy_up.TidyUp, now: float) -> None:
        if not _ASKED:
            return
        _ASKED.clear()
        every, tidy_up.EVERY = tidy_up.EVERY, 0.0
        try:
            hourly(self, now)
        finally:
            tidy_up.EVERY = every

    tidy_up.TidyUp.tick = tick  # pyright: ignore[reportAttributeAccessIssue] - the fixture's own


def _seed(fixture: Drafts) -> dict[str, object]:
    now = time.time()
    mailbox = fixture.google.mailbox(ADDRESS)
    # The emails Olivia's and Dana's drafts answer on their threads.
    mailbox.add(
        Mail(
            OLIVIA_THREAD,
            "Olivia Grange <olivia@tessellate.example>",
            "Moving Thursday's diligence call?",
            text="Thursday no longer works for me. Could you send other times?",
            to=ADDRESS,
            received=int(now * 1000),
        )
    )
    mailbox.add(
        Mail(
            DANA_THREAD,
            "Dana Ito <dana@quarry.example>",
            "Pilot pricing",
            text="Could you confirm the pilot price before I take it to finance?",
            to=ADDRESS,
            received=int(now * 1000),
        )
    )
    config.save_rep_timezone("UTC")
    with closing(connect()) as database:
        # The one-time look over Open items is done, so asking the tidy-up runs only its hour's.
        with transaction(database):
            open_items_cleanup.started(database, None, now)
        google = next(
            account.id
            for account in connections.list_connections(database)
            if account.provider == "google"
        )
        replies = {
            "phil": (
                "NGL-778: Helena silent, signature due tomorrow",
                ("phil@northgate.example", "Re: General liability renewal NGL-778"),
                "Phil,\n\nHelena is travelling; the signed application follows tomorrow.",
                now - 8 * 86400,
                None,
            ),
            "rosa": (
                "Rosa's renewal: a reminder is ready",
                ("rosa@harbor.example", "Re: Renewal paperwork"),
                "Rosa,\n\nA reminder that the renewal paperwork is due Friday.",
                now - 86400,
                None,
            ),
            "gwen": (
                "Board pack for Gwen is ready to send",
                ("gwen@ashby.example", "Re: Board meeting: agenda and pack timing"),
                "Gwen,\n\nAttached is the Q3 board update.",
                now,
                None,
            ),
            "marty": (
                "Pylon demo: two times ready for Marty",
                ("marty@pylon.example", "Re: Acme demo"),
                "Marty,\n\nCould we do Friday at 09:00 or Monday at 10:00 Pacific?",
                now,
                None,
            ),
            "olivia": (
                "Olivia Grange: diligence-call times ready",
                ("olivia@tessellate.example", "Re: Moving Thursday's diligence call?"),
                "Hi Olivia,\n\nCould we do today at 16:00 Eastern?",
                now,
                OLIVIA_THREAD,
            ),
            "dana": (
                "Dana Ito: pilot price ready to confirm",
                ("dana@quarry.example", "Re: Pilot pricing"),
                "Hi Dana,\n\nThe pilot is $12,000 for the quarter.",
                now,
                DANA_THREAD,
            ),
        }
        made: dict[str, tuple[str, str]] = {}
        for name, (title, (to, subject), body, at, thread) in replies.items():
            task = _card(database, name, title, at)
            made[name] = (task.id, _reply(database, task, google, to, subject, body, at, thread))
        ivan = _card(database, "ivan", "Ivan's deal: move it to Negotiation", now)
        made["ivan"] = (ivan.id, _held(database, ivan, now))
        for name in ("phil", "rosa", "ivan"):
            with transaction(database):
                database.execute(
                    "UPDATE tasks SET status='stopped',stop_requested=1 WHERE id=?",
                    (made[name][0],),
                )
        # An older release's withdraw, which let go only of the work it stopped itself.
        execution_attention.withdraw(
            database, made["phil"][0], now, "The policy lapsed on 31 October."
        )
        with transaction(database):
            card_moments.keep(database, made["gwen"][0], now + 120, "before Gwen's 17:00 deadline")
            card_moments.keep(database, made["marty"][0], now + 3 * 3600, "before Marty's demo")
    _CARDS.update({name: card for name, (card, _) in made.items()})
    return {name: {"card": card, "waiting": waiting} for name, (card, waiting) in made.items()}


def _card(database: Any, name: str, title: str, at: float) -> tasks.Task:
    """A card of Atlas's own work on an Open item of its own, shown at `at`, its work waiting on
    the user's yes: its work's task."""
    with transaction(database):
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="job", model="scripted", now=at)
        message = sessions.add_message(database, session, sessions.Message("user", title), now=at)
        task = tasks.begin(
            database,
            session_id=session,
            message_id=message,
            instruction=title,
            trigger="job",
            toolset="proactive",
            owner="seed",
            now=at,
        )
        item = open_items.add(
            database,
            {
                "goal_key": f"verify-{name}",
                "text": title,
                "done_when": "What the card asks went or is no longer needed",
                "waiting_on": "user",
                "check_at": None,
            },
            evidence=f"{title}.",
            task_id="",
            now=at,
        )
        _ITEMS[name] = item.id
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,visible,shown_at,open_item_id,communication) "
            "VALUES(?,NULL,?,?,'check',?,1,?,?,?)",
            (task.id, title, at, item.id, at, item.id, "It waits for your yes."),
        )
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason='approval',owner=NULL WHERE id=?",
            (task.id,),
        )
    return task


def _reply(
    database: Any,
    task: tasks.Task,
    google: str,
    to: str,
    subject: str,
    body: str,
    at: float,
    thread: str | None,
) -> str:
    """The reply `task` drafted to `to` on `subject`, from the connected mailbox: its id."""
    with transaction(database):
        draft = approvals.create_card(
            database,
            session_id=task.session_id,
            tool_call_id=f"seeded-{task.id}",
            connection_id=google,
            account=ADDRESS,
            kind="email.send",
            payload={
                "to": [to],
                "cc": [],
                "bcc": [],
                "attachments": [],
                "subject": subject,
                "body": body,
                **({"thread_id": thread} if thread else {}),
            },
            summary=f"Email to {to}: {subject}",
            now=at,
        )
        action_reviews.bind(database, draft.id, task)
    return draft.id


def _held(database: Any, task: tasks.Task, at: float) -> str:
    """A CRM change `task` asked to make, held for the user's approval: its id."""
    with transaction(database):
        held = approvals.create_card(
            database,
            session_id=task.session_id,
            tool_call_id=f"seeded-{task.id}",
            connection_id=None,
            account="Atlas",
            kind="auto_review.action",
            payload={
                "tool": "crm_change",
                "arguments": {"record": "companies/ivan.md#Ivan pilot", "stage": "Negotiation"},
                "reason": "Nobody asked for this.",
                "rule": None,
                "review_failed": False,
            },
            summary="Move Ivan pilot to Negotiation",
            now=at,
        )
        action_reviews.bind(database, held.id, task)
    return held.id


def _tidy_up(fixture: Drafts) -> dict[str, object]:
    """One tidy-up now: asked to redo Olivia's card with new times, it is refused; it withdraws
    Rosa's card; and for Dana's new price it withdraws her card saying what changed and starts
    her item's Wake-up afresh, which drafts the corrected reply and publishes its card."""
    if not {"olivia", "rosa", "dana"} <= _ITEMS.keys():
        raise ValueError("Run stale-drafts first.")
    dana = _ITEMS["dana"]

    def afresh(body: dict[str, Any]) -> bool:
        # Dana's Wake-up, which the tidy-up started; its first message says why.
        return (
            not is_side_call(body)
            and "## Looking into a change" in prompt_sent(body)
            and PRICE in json.dumps(body)
        )

    def tidy(body: dict[str, Any]) -> bool:
        return tidying(body) and not is_side_call(body) and not afresh(body)

    def withdraw(name: str, why: str) -> ToolCall:
        withdrawing = {"action": "withdraw_card", "id": _ITEMS[name], "card": _CARDS[name]}
        return ToolCall("UpdateOpenItems", {**withdrawing, "reason": why})

    def start(item: str, why: str) -> ToolCall:
        return ToolCall(
            "StartWakeUp", {"open_item": item, "why": why, "sources": [], "area": "none"}
        )

    for step in (
        start(_ITEMS["olivia"], STALE),
        withdraw("rosa", ROSA_DONE),
        start(dana, PRICE),
        withdraw("dana", PRICE),
        start(dana, PRICE),
    ):
        fixture.model.reply(step, when=tidy)
    fixture.model.reply("Tidied.", when=tidy)
    fixture.model.reply(
        ToolCall(
            "DraftExternalMessage",
            {
                "platform": "email",
                "account": ADDRESS,
                "thread_id": DANA_THREAD,
                "to": ["dana@quarry.example"],
                "body": "Hi Dana,\n\nThe pilot is $14,000 for the quarter, as the deal now says.",
            },
        ),
        when=afresh,
    )
    fixture.model.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Dana Ito: corrected pilot price ready to confirm",
                "text": "Her deal's price changed in HubSpot, so the reply quotes the new one.",
                "category": "answer",
                "reason": "Dana is taking the price to finance.",
                "intent": "prepared_action",
                "open_item": dana,
            },
        ),
        when=afresh,
    )
    fixture.model.reply("Corrected.", when=afresh)
    _ASKED.append(True)
    return {"tidy_up": "asked", "items": _ITEMS}


SCENARIOS = {"stale-drafts": _seed, "tidy-up": _tidy_up}
