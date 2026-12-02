"""The notices tables' rows and driver (tests/api/test_proactive_cases_notices_*.py): a row's
steps (cards Atlas brings, the clock's moves, a Device's claims and what Home and What Atlas did
show), and the world that drives each through a Linear change's Wake-up on the whole engine."""

import json
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from time import monotonic, sleep
from typing import Any, Literal

import pytest
from fastapi.testclient import TestClient

from atlas import config, paths
from atlas.config_proactivity import Hours, WritingFirst
from atlas.memory import lessons
from atlas.memory.lessons import Add, Evidence
from atlas.store import notifications, open_items
from atlas.store.db import connect
from tests.api.model_calls import at_rest, deciding
from tests.api.rpc import Json, Rpc
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.reviewer import hold_what_reaches_people
from tests.waits import HANG_GUARD, quiet_for, until

type Kind = Literal["question", "result", "stuck", "draft", "quiet", "chat"]

# 15:00 UTC on Friday 9 October 2026: 11:00 in New York, midnight in Tokyo.
START = datetime(2026, 10, 9, 15, 0, tzinfo=UTC)
UNANSWERED = "went unanswered"


@dataclass(frozen=True)
class Card:
    """A card a Wake-up brings (or, `chat`, a question the user's own chat asks), on an Open item
    of its own: `deadline` after it comes, its own `useful_until` (the user's wall clock, as the
    model writes it), an `urgent` reason or a `quiet` one."""

    label: str
    kind: Kind = "question"
    urgent: str = ""
    quiet: str = ""
    deadline: timedelta | None = None
    useful_until: str = ""
    # A moment already past first, refused, then the card without one.
    late_moment: str = ""


@dataclass(frozen=True)
class At:
    """The clock moves to this long after the row's start."""

    after: timedelta


@dataclass(frozen=True)
class Claim:
    """A Device claims its notices and shows each (acknowledges it): exactly these cards'."""

    rings: tuple[str, ...] = ()


@dataclass(frozen=True)
class Listed:
    """Home lists these cards, still in front of the user, and not those `gone`."""

    shown: tuple[str, ...] = ()
    gone: tuple[str, ...] = ()


@dataclass(frozen=True)
class Ended:
    """The card left Home as gone unanswered, its work stopped, its item still open."""

    label: str


@dataclass(frozen=True)
class Urgency:
    label: str
    is_: str | None


@dataclass(frozen=True)
class Stop:
    """The user's Stop of the card's work."""

    label: str


@dataclass(frozen=True)
class DraftGone:
    """The card's draft no longer waits on Needs you, ended with these words."""

    label: str
    words: str = ""


@dataclass(frozen=True)
class InTrail:
    label: str


@dataclass(frozen=True)
class Answered:
    """A tool's answer in the card's run held these words."""

    words: str


@dataclass(frozen=True)
class Compare:
    """The settle's comparison of simultaneous cards (`api.notification_settle`) withdraws this
    card as a duplicate, or, with none, finds nothing to merge."""

    withdraws: str | None = None


@dataclass(frozen=True)
class Compared:
    """How many model calls the comparison made (each reply it was scripted is one)."""

    calls: int


type Step = (
    Card
    | At
    | Claim
    | Listed
    | Ended
    | Urgency
    | Stop
    | DraftGone
    | InTrail
    | Answered
    | Compare
    | Compared
)


def settling(request: Json) -> bool:
    return "notification settle" in str(request.get("input"))


@dataclass(frozen=True)
class Row:
    id: str
    steps: tuple[Step, ...]
    zone: str | None = "America/New_York"
    start: datetime = START
    daily: int | None = None
    users_daily: int | None = None
    hours: tuple[time, time] | None = None
    day_end_hour: int | None = None
    settle: float = 0.0
    xfail: str = ""
    # A line of LESSONS.md's Bring less or quietly, the reason a quiet card needs
    # (`card_arrival.NO_REASON`).
    lesson: str = ""


@dataclass
class World:
    rpc: Rpc
    browser: TestClient
    fake_openai: FakeOpenAI
    clock: MovableClock
    row: Row
    cards: dict[str, str] = field(default_factory=dict[str, str])
    items: dict[str, str] = field(default_factory=dict[str, str])
    account: str = ""


def _configure(row: Row) -> None:
    if row.lesson:
        evidence = Evidence(START.date(), START.date(), 5, 0, 0, ())
        lessons.edit(
            [Add("bring_less", row.lesson, evidence, "five seen, none acted on")],
            by="review",
            now=START,
            forgotten=lambda _: False,
        )
    if row.zone:
        config.save_rep_timezone(row.zone)
    proactivity: dict[str, Any] = {}
    if row.daily is not None:
        proactivity["daily_notifications"] = row.daily
    if row.day_end_hour is not None:
        proactivity["rounds"] = {"day_end_hour": row.day_end_hour}
    if proactivity:
        config.save_line("proactivity", json.dumps(proactivity))
    if row.hours or row.users_daily is not None:
        config.save_writing_first(
            WritingFirst(
                hours=Hours(start=row.hours[0], end=row.hours[1]) if row.hours else None,
                notifications_a_day=row.users_daily,
            )
        )


def _item(world: World, card: Card) -> str:
    now = world.clock().timestamp()
    deadline = (now + card.deadline.total_seconds()) if card.deadline is not None else None
    with closing(connect()) as database:
        item = open_items.add(
            database,
            {
                "goal_key": "item-" + card.label,
                "text": f"Follow up {card.label}'s pilot.",
                "done_when": "The pilot is signed.",
                "next": "Read the latest words.",
                "waiting_on": "user",
                "check_at": 4102444800,
                **({"deadline": deadline} if deadline is not None else {}),
            },
            evidence="Seen earlier.",
            task_id="",
            now=now,
        )
    world.items[card.label] = item.id
    return item.id


def _replies(world: World, card: Card) -> list[tuple[Any, ...]]:
    item = _item(world, card) if card.kind not in {"draft", "quiet", "chat"} else ""
    moment = (
        {"useful_until": card.useful_until, "useful_until_why": "before the pilot call"}
        if card.useful_until
        else {}
    )
    question = {
        "questions": [
            {"question": f"Send {card.label} the pilot terms?", "options": ["Yes", "No"]}
        ],
        "open_item": item,
        **({"quiet": card.quiet} if card.quiet else {}),
    }
    result = {
        "title": f"{card.label}'s pilot moved",
        "text": f"{card.label}'s pilot moved to legal.",
        "category": "grow",
        "reason": "The pilot can grow into a deal.",
        "open_item": item,
        **moment,
        **({"urgent": card.urgent} if card.urgent and not card.quiet else {}),
        **({"quiet": card.quiet} if card.quiet else {}),
    }
    # A card naming both is refused first, then brought quiet alone.
    both = card.urgent and card.quiet
    if card.kind == "question":
        late = (
            [
                (
                    ToolCall(
                        "AskUserQuestion",
                        {
                            **question,
                            "useful_until": card.late_moment,
                            "useful_until_why": "before the standup",
                        },
                    ),
                )
            ]
            if card.late_moment
            else []
        )
        return [*late, (ToolCall("AskUserQuestion", {**question, **moment}),)]
    if card.kind == "result":
        return [(ToolCall("PublishResultCard", result),), ("Told the user.",)]
    if card.kind == "stuck":
        stuck = {
            **result,
            "title": f"{card.label}'s pilot is blocked",
            "stuck_reason": f"{card.label}'s security review is still open.",
            "stuck_fix": "try_again",
        }
        refused = [(ToolCall("PublishResultCard", {**stuck, "urgent": card.urgent}),)]
        return [
            *(refused if both else []),
            (ToolCall("PublishResultCard", stuck),),
            ("Stuck until you help.",),
        ]
    if card.kind in {"draft", "chat"}:
        arguments: Json = {
            "connection": world.account,
            "request_id": "comment-" + card.label,
            "fields": {
                "issueId": "22222222-2222-4222-8222-222222222222",
                "body": f"Confirming Friday for {card.label}'s pilot.",
            },
        }
        comment = ToolCall("CreateLinearComment", arguments)
        quiet = ToolCall("CreateLinearComment", {**arguments, "quiet": card.quiet})
        if card.quiet and card.kind == "chat":
            # Quiet is Atlas's own work's word: the chat's call naming it is refused, then made
            # again without it.
            return [(quiet,), (comment,), ("The comment waits for your review.",)]
        return [(quiet if card.quiet else comment,), ("The comment waits for your review.",)]
    return [("Nothing to tell.",)]


def _cards(world: World) -> list[Json]:
    return world.rpc.call("execution.list")["cards"]


def _bring(world: World, card: Card) -> None:
    known = {c["id"] for c in _cards(world)}
    tasks_before = {t["id"] for t in world.rpc.call("task.list")["tasks"]}
    # Each Wake-up's change carries its own moment, which every request of its run holds, so its
    # replies go to it whatever order the runs call the model in.
    stamp = world.clock().timestamp() - len(world.cards)
    mark = str(int(stamp * 1000))
    for reply in _replies(world, card):
        if card.kind == "chat":
            world.fake_openai.reply(*reply)
        else:
            world.fake_openai.reply(
                *reply, when=lambda request, mark=mark: mark in json.dumps(request.get("input"))
            )
    if card.kind == "chat":
        session = world.rpc.call("session.create")["session_id"]
        world.rpc.submit(session, "Comment on the pilot issue that Friday works.")
        world.cards[card.label] = session
        return
    else:
        assert post(world.browser, body(when=stamp), delivery=card.label).status_code == 200

    def made() -> str | None:
        listed = world.rpc.call("task.list")["tasks"]
        new = [t for t in listed if t["id"] not in tasks_before and t["parent_id"] is None]
        if not new or not at_rest(listed) or deciding():
            return None
        if card.kind == "quiet":
            return new[0]["id"]
        fresh = [c for c in _cards(world) if c["id"] not in known]
        needs = card.kind != "result"
        ready = [c for c in fresh if c["needs_you"] == needs and c["task"]["status"] != "running"]
        return ready[0]["id"] if ready else None

    world.cards[card.label] = waited(made, lambda: _state(world))


def waited(check: Callable[[], Any], state: Callable[[], object]) -> Any:
    """What `check` found once it finds something, or a failure saying where the engine stood."""
    deadline = monotonic() + HANG_GUARD
    while not (found := check()):
        assert monotonic() < deadline, state()
        sleep(0.05)
    return found


def _state(world: World) -> object:
    tasks = world.rpc.call("task.list")["tasks"]
    return {
        "tasks": [
            (t["id"][:6], t["status"], t["wait_reason"], t["instruction"][:60]) for t in tasks
        ],
        "cards": [(c["title"], c["needs_you"], c["task"]["status"]) for c in _cards(world)],
        "requests": len(world.fake_openai.requests),
    }


def _claim(world: World, step: Claim) -> None:
    wanted = {world.cards[label] for label in step.rings}
    seen: dict[str, Json] = {}

    def collect() -> bool:
        notices = world.rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
        if notices:
            world.rpc.call(
                "notification.ack", {"device_id": "mac", "ids": [n["id"] for n in notices]}
            )
        chats = set(world.cards.values())
        for n in notices:
            seen[str(n["session_id"]) if n["session_id"] in chats else str(n["task_id"])] = n
        return set(seen) >= wanted

    if wanted:
        until(collect)
    assert quiet_for(0.4, lambda: not collect() or set(seen) - wanted), (
        _named(world, set(seen)),
        seen,
        _state(world),
    )
    assert set(seen) == wanted, (_named(world, set(seen)), step.rings, seen)


def _named(world: World, ids: set[str]) -> list[str]:
    by_id = {card: label for label, card in world.cards.items()}
    return sorted(by_id.get(identifier, identifier) for identifier in ids)


def _ended(world: World, label: str) -> None:
    card = world.cards[label]
    until(lambda: card not in {c["id"] for c in _cards(world)})
    after = world.rpc.call("execution.get", {"task_id": card})["card"]
    assert after["dismissed"] is True, after
    assert UNANSWERED in (after["withdrawn_reason"] or ""), after["withdrawn_reason"]
    if label in world.items:
        with closing(connect()) as database:
            item = open_items.get(database, world.items[label])
        assert item is not None and item.status == "open", item
        block = paths.open_items_file().read_text().split(f"(id: {world.items[label]})", 1)[1]
        assert "- Decisions asked:" in block.split("\n## ", 1)[0], block[:1500]


def _listed(world: World, step: Listed) -> None:
    shown = {world.cards[label] for label in step.shown}
    gone = {world.cards[label] for label in step.gone}

    def wrong() -> bool:
        listed = {c["id"] for c in _cards(world)}
        return not shown <= listed or bool(gone & listed)

    until(lambda: not wrong())
    assert quiet_for(0.6, wrong), [c["title"] for c in _cards(world)]


def _draft_gone(world: World, step: DraftGone) -> None:
    def waiting() -> list[Json]:
        return [
            c
            for c in world.rpc.call("approval.list")["cards"]
            if c["status"] == "pending" and c["execution_id"] == world.cards[step.label]
        ]

    until(lambda: not waiting())
    if step.words:
        card = world.rpc.call("execution.get", {"task_id": world.cards[step.label]})["card"]
        reviews = card["reviews"]
        assert reviews and all(r["status"] != "pending" for r in reviews), reviews
        assert any(step.words in json.dumps(r) for r in reviews), reviews


def drive(world: World) -> None:
    row = world.row
    # The engine's own passes remember when they last ran, so its clock only moves on.
    assert row.start >= world.clock.now, "a row starts no earlier than the engine did"
    world.clock.now = row.start
    _configure(row)
    ambient(world.rpc, world.browser)
    world.account = world.rpc.call("connection.list")["connections"][-1]["id"]
    for step in row.steps:
        if isinstance(step, Card):
            _bring(world, step)
        elif isinstance(step, At):
            world.clock.now = row.start + step.after
        elif isinstance(step, Claim):
            _claim(world, step)
        elif isinstance(step, Listed):
            _listed(world, step)
        elif isinstance(step, Ended):
            _ended(world, step.label)
        elif isinstance(step, Urgency):
            card = next(c for c in _cards(world) if c["id"] == world.cards[step.label])
            assert card["urgency"] == step.is_, (step, card["urgency"])
        elif isinstance(step, Stop):
            world.rpc.call("task.stop", {"task_id": world.cards[step.label]})
        elif isinstance(step, DraftGone):
            _draft_gone(world, step)
        elif isinstance(step, Compare):
            if step.withdraws:
                label = step.withdraws
                world.fake_openai.reply(
                    ToolCall(
                        "UpdateOpenItems",
                        lambda _, label=label: {
                            "action": "withdraw_card",
                            "id": world.items[label],
                            "card": world.cards[label],
                            "reason": "Another card already asks the same.",
                        },
                    ),
                    when=settling,
                )
            world.fake_openai.reply("Compared the new cards.", when=settling)
        elif isinstance(step, Compared):
            runs = [r for r in world.fake_openai.requests if settling(r)]
            assert len(runs) == step.calls, len(runs)
        elif isinstance(step, InTrail):
            records = {r["id"] for r in world.rpc.call("trail.list")["records"]}
            assert "result:" + world.cards[step.label] in records, sorted(records)
        else:
            answers = [
                str(part.get("output", ""))
                for request in world.fake_openai.requests
                for part in request.get("input", [])
                if part.get("type") == "function_call_output"
            ]
            assert any(step.words in answer for answer in answers), answers


H = timedelta(hours=1)
M = timedelta(minutes=1)

# 11:00 in New York: its working day ends at 20:00 there, nine hours on.
DAY_END = 9 * H


def hours(start: int, end: int) -> tuple[time, time]:
    return (time(start), time(end))


def utc(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=UTC)


# The fixtures every notices table's file takes (`from ... import linear_clock as linear_clock`).
@pytest.fixture
def linear_clock(clock: MovableClock) -> MovableClock:
    return clock


@pytest.fixture
def linear_options() -> dict[str, Any]:
    """No morning brief: its own card would ring when a row's clock reaches the morning."""
    return {"run_briefs": False}


@pytest.fixture(autouse=True)
def nobody_asked(fake_openai: FakeOpenAI) -> None:
    """Auto Review holds the Wake-up's comment on its own card (tests/fakes/reviewer.py)."""
    hold_what_reaches_people(fake_openai)


def rows(table: list[Row]) -> list[Any]:
    """`table`'s rows as the cases of a test, a row known to fail held to failing."""
    return [
        pytest.param(row, id=row.id, marks=[pytest.mark.xfail(strict=True, reason=row.xfail)])
        if row.xfail
        else pytest.param(row, id=row.id)
        for row in table
    ]


def run_row(
    row: Row,
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Drive `row` through the whole engine, under its own settle when it names one."""
    if row.settle:
        monkeypatch.setattr(notifications, "SETTLE", row.settle)
    drive(World(rpc, browser, fake_openai, clock, row))
