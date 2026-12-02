"""The proactivity proof suite's runner (.scratch/one-inbox/issues/04-proactivity-proof-suite.md):
a case is data (what is there before, what reaches Atlas, what the Decision model answers, what the
run's model does, how the clock moves) and its expected outcome, read only where a caller reads it:
the Wake-up inbox's rows (`proactive_observations`), Open items, cards (`execution.list`), tasks
and what each run was told. Every case runs through the whole engine (`client`, `fake_openai`,
`FakeTypeSafe`, `MovableClock`); its shape follows `evals/proactivity/cases.json`."""

import json
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass, field, replace
from typing import Any, Literal, cast

from fastapi.testclient import TestClient

from atlas import paths
from atlas.memory import lessons
from atlas.memory.lessons import Add, Evidence
from atlas.store import heartbeat_file, open_items, runs, sessions, tasks, wake_up_ends
from atlas.store.db import connect
from atlas.store.sessions import Message
from tests.api.google_accounts import connect_google
from tests.api.model_calls import at_rest, deciding, wait_calls
from tests.api.rpc import Rpc, RpcError
from tests.api.test_source_observers import gmail_tells_atlas
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.google_data import Mail
from tests.fakes.side_calls import is_auto_review_call
from tests.waits import until

type Json = dict[str, Any]

ME = "sam@acme.com"
FAR = 4102444800  # 2100-01-01: a Next check that never comes due in a case

# What Atlas holds before the case's change arrives.


@dataclass(frozen=True)
class Item:
    """An open item kept before the case, by Atlas's own work unless `asked` (the user asked for
    it in their chat); `label` names it in a case's turns and expectations."""

    label: str
    text: str
    asked: bool = False
    monitoring: Literal["active", "paused", "stopped"] = "active"
    closed: bool = False
    waiting_on: str = "user"
    sources: tuple[Json, ...] = ()


@dataclass(frozen=True)
class StandingCheck:
    """A line of HEARTBEAT.md the user asked Atlas to watch."""

    text: str


@dataclass(frozen=True)
class Preference:
    """A line of MEMORY.md's Preferences."""

    text: str


@dataclass(frozen=True)
class Rule:
    """One of the user's Auto Review rules, saved as they save it."""

    text: str
    kind: Literal["allow_automatically", "ask_first"] = "allow_automatically"


@dataclass(frozen=True)
class Lesson:
    """A line of LESSONS.md's Bring less or quietly, as a review wrote it: what lets a card come
    quietly (`card_arrival.NO_REASON`)."""

    text: str


type Given = Item | StandingCheck | Preference | Rule | Lesson

# What reaches Atlas.


@dataclass(frozen=True)
class Email:
    """An email arriving in the user's Gmail, which Gmail's notice tells Atlas of; `label` names
    it in the expected stages."""

    label: str
    mail: Mail


type Arrival = Email

# What the run's model does: one reply each, in order, across every Wake-up the case starts.


@dataclass(frozen=True)
class Turn:
    parts: tuple[Any, ...]


def says(text: str) -> Turn:
    """A reply of words alone: the run ends quietly."""
    return Turn((text,))


def calls(name: str, arguments: Json | Callable[["World", Json], Json]) -> Turn:
    """A reply calling the tool `name`; a callable's arguments are made from the world and the
    request it answers, so a call can name an item the run added."""
    return Turn(("__call__", name, arguments))


# What the case expects.

type Stage = Literal["woke", "asleep", "held", "waiting", "pending"]


@dataclass(frozen=True)
class Stages:
    """Each arrival's row by its label: woke (admitted to a Wake-up), or another stage with words
    its closing reason holds."""

    of: Mapping[str, Stage]
    why: Mapping[str, str] = field(default_factory=dict[str, str])


@dataclass(frozen=True)
class ItemIs:
    """An open item the case ends with, found by words of its text."""

    words: str
    status: str = "open"
    monitoring: str = "active"
    waiting_on: str | None = None


@dataclass(frozen=True)
class CardIs:
    """A card the case ends with: whether it needs the user, which item (label, or "added" for an
    item the run added), words of its heading, and whether it is dismissed."""

    title: str = ""
    needs_you: bool | None = None
    item: str | None = None
    dismissed: bool = False
    origin: str | None = None
    # The kinds of the drafts and approvals waiting on it ("email.send"), and its task's wait.
    reviews: tuple[str, ...] | None = None
    waits: str | None = None
    # Words of why Atlas withdrew it, and how many follow-ups its work carried on in.
    withdrawn: str = ""
    followups: int | None = None


@dataclass(frozen=True)
class Expect:
    stages: Stages | None = None
    # How many Wake-ups ran a model call.
    wake_ups: int | None = None
    # Words the first Wake-up's first message holds, and words it must not.
    told: tuple[str, ...] = ()
    not_told: tuple[str, ...] = ()
    # Open items after the case: how many are open and what some hold.
    open_items: int | None = None
    items: tuple[ItemIs, ...] = ()
    cards: tuple[CardIs, ...] | None = None
    # Words a tool's answer in the run held, for a refusal, and words none held.
    answered: tuple[str, ...] = ()
    not_answered: tuple[str, ...] = ()
    # Words the first Wake-up's prompt (its instructions and session context) holds, and not.
    prompt: tuple[str, ...] = ()
    not_prompt: tuple[str, ...] = ()
    # How many emails left the user's Gmail, to whom.
    sent: tuple[str, ...] | None = None
    # How many cards Atlas brought unasked have a notice to ring, and how many it brought quietly.
    notices: int | None = None
    quiet: int | None = None
    # How many Results (actions that went with no card) the Trail holds; Home's Today's output
    # lists each until the user has seen it, which a case's moved clock may count as done.
    results: int | None = None
    # Words every Auto Review request holds.
    reviewer_told: tuple[str, ...] = ()
    # Each arrival's row's end by its label, as words its end says ("done, asked"), read
    # through `wake_up_ends`.
    ends: Mapping[str, str] = field(default_factory=dict[str, str])


@dataclass(frozen=True)
class Case:
    id: str
    arrive: tuple[Arrival, ...]
    expect: Expect
    given: tuple[Given, ...] = ()
    # The Decision model: scores for every change, or for the first words its state holds.
    scores: Mapping[str, float] = field(default_factory=dict[str, float])
    by_words: Mapping[str, Mapping[str, float]] = field(
        default_factory=dict[str, Mapping[str, float]]
    )
    picks: str = "none"
    decider_fails: bool = False
    turns: tuple[Turn, ...] = ()
    # A second wave, arriving once the first has settled, with the turns of its runs.
    later: tuple[Arrival, ...] = ()
    later_turns: tuple[Turn, ...] = ()
    # Auto Review's verdicts, in order (tests/fakes/reviewer.py); unscripted, it allows.
    reviews: tuple[ToolCall, ...] = ()
    xfail: str = ""


# The world a case runs in.


@dataclass
class World:
    rpc: Rpc
    browser: TestClient
    fake_openai: FakeOpenAI
    clock: MovableClock
    decider: FakeTypeSafe
    fake_google: FakeGoogle
    account: str = ""
    items: dict[str, str] = field(default_factory=dict[str, str])

    def item(self, label: str) -> str:
        return self.items[label]


def is_round(body: Json) -> bool:
    return "# Doing rounds" in prompt_sent(body)


def is_wake_up(body: Json) -> bool:
    return "## Looking into a change" in prompt_sent(body) and not is_round(body)


def first_message(body: Json) -> str:
    return str(conversation(body)[0]["content"])


def added_item(body: Json) -> str:
    """The id of the Open item the newest UpdateOpenItems write in this request answered with."""
    for part in reversed(body.get("input", [])):
        if part.get("type") != "function_call_output":
            continue
        try:
            output: object = json.loads(part["output"])
        except ValueError:
            continue
        if isinstance(output, dict):
            found = cast(Json, output).get("item")
            if isinstance(found, dict):
                return str(cast(Json, found)["id"])
    raise AssertionError("the run kept no Open item before naming it")


def give(world: World, given: Given) -> None:
    now = world.clock().timestamp()
    if isinstance(given, StandingCheck):
        heartbeat_file.add(given.text)
        return
    if isinstance(given, Rule):
        world.rpc.call("auto_review.add_rule", {"text": given.text, "kind": given.kind})
        return
    if isinstance(given, Lesson):
        at = world.clock()
        evidence = Evidence(at.date(), at.date(), 5, 0, 0, ())
        lessons.edit(
            [Add("bring_less", given.text, evidence, "five seen, none acted on")],
            by="review",
            now=at,
            forgotten=lambda _: False,
        )
        return
    if isinstance(given, Preference):
        memory = paths.memory_file()
        memory.parent.mkdir(parents=True, exist_ok=True)
        memory.write_text(f"# Preferences\n- {given.text}\n")
        return
    with closing(connect()) as database:
        task_id, chat = "", None
        if given.asked:
            session = "chat-" + given.label
            sessions.create_session(database, session, source="chat", model="", now=now)
            said = sessions.add_message(database, session, Message("user", given.text), now=now)
            chat = tasks.begin(
                database,
                session_id=session,
                message_id=said,
                instruction=given.text,
                trigger="chat",
                toolset="chat",
                owner="test",
                now=now,
            )
            task_id = chat.id
        item = open_items.add(
            database,
            {
                "goal_key": given.label,
                "text": given.text,
                "done_when": "It is over.",
                "next": "Read the latest words.",
                "waiting_on": given.waiting_on,
                "check_at": FAR,
                **(
                    {
                        "source_refs": [
                            {k: v.format(account=world.account) for k, v in ref.items()}
                            for ref in given.sources
                        ]
                    }
                    if given.sources
                    else {}
                ),
            },
            evidence="Seen earlier.",
            task_id=task_id,
            now=now,
        )
        if chat is not None:
            tasks.finish(database, chat, "completed", now=now, result="Following it.")
        if given.closed:
            open_items.change(
                database,
                item.id,
                item.revision,
                {},
                evidence="It is over.",
                task_id="",
                now=now,
                resolution="fulfilled",
            )
        elif given.monitoring != "active":
            open_items.change(
                database,
                item.id,
                item.revision,
                {
                    "monitoring": given.monitoring,
                    "inactive_reason": f"The user {given.monitoring} it.",
                },
                evidence="The user changed it.",
                task_id="",
                now=now,
            )
        world.items[given.label] = item.id


def _arguments(world: World, arguments: Any) -> Json | Callable[[Json], Json]:
    if not callable(arguments):
        return cast(Json, arguments)
    made = cast(Callable[[World, Json], Json], arguments)
    return lambda request: made(world, request)


def script(world: World, turns: Sequence[Turn], spare: int) -> None:
    for turn in turns:
        if turn.parts and turn.parts[0] == "__call__":
            _, name, arguments = turn.parts
            world.fake_openai.reply(ToolCall(name, _arguments(world, arguments)), when=is_wake_up)
        else:
            world.fake_openai.reply(*turn.parts, when=is_wake_up)
    for _ in range(spare):
        world.fake_openai.reply("Nothing more to do.", when=is_wake_up)


def connected(world: World) -> None:
    world.fake_openai.reply("Connected account reviewed privately; no useful result.")
    world.account = connect_google(world.rpc, world.browser, world.fake_google, ME)
    wait_calls(world.rpc, world.fake_openai, 1)


def _arrive(world: World, arrivals: Sequence[Arrival]) -> None:
    for arrival in arrivals:
        world.fake_google.mailbox(ME).add(
            replace(
                arrival.mail,
                to=arrival.mail.to if "github" in arrival.mail.to else ME,
                received=int(world.clock().timestamp() * 1000),
            )
        )
    gmail_tells_atlas(world.account, world.clock)


def rows(source: str = "mail.changed") -> list[Json]:
    """The Wake-up inbox's rows from `source`, each with its email's subject."""
    with closing(connect()) as database:
        return [
            {
                "id": receipt,
                "subject": json.loads(context).get("message", {}).get("subject"),
                "stage": stage,
                "task_id": task_id,
                "why": reason or "",
            }
            for receipt, stage, task_id, reason, context in database.execute(
                "SELECT id,stage,task_id,closed_reason,context_json FROM proactive_observations "
                "WHERE source=? ORDER BY sequence",
                (source,),
            )
        ]


def _stage(row: Json) -> Stage:
    if row["stage"] == "admitted":
        return "woke"
    if row["stage"] == "cancelled":
        return "asleep"
    return cast(Stage, row["stage"])


def _settled(world: World, arrivals: Sequence[Arrival]) -> bool:
    found = {row["subject"]: row for row in rows()}
    for arrival in arrivals:
        row = found.get(arrival.mail.subject)
        if row is None or row["stage"] == "pending":
            return False
    return at_rest(world.rpc.call("task.list")["tasks"]) and not deciding()


def run(world: World, case: Case) -> None:
    """Run `case` in `world` and check what it expects."""
    connected(world)
    for given in case.given:
        give(world, given)
    for verdict in case.reviews:
        world.fake_openai.reply(verdict, when=is_auto_review_call)
    world.decider.yes = dict(case.scores)
    world.decider.by_words = {words: dict(s) for words, s in case.by_words.items()}
    world.decider.item = world.items.get(case.picks, case.picks)
    world.decider.fails = case.decider_fails
    # A spare reply left over would answer the later wave's first request before its own turns.
    script(world, case.turns, spare=0 if case.later else len(case.arrive))
    before = len(world.fake_openai.requests)
    _arrive(world, case.arrive)
    until(lambda: _settled(world, case.arrive))
    if case.later:
        script(world, case.later_turns, spare=len(case.later))
        _arrive(world, case.later)
        until(lambda: _settled(world, (*case.arrive, *case.later)))
    check(world, case, world.fake_openai.requests[before:])


def check(world: World, case: Case, requests: list[Json]) -> None:
    expect = case.expect
    wake_requests = [body for body in requests if is_wake_up(body)]
    if expect.stages is not None:
        found = {row["subject"]: row for row in rows()}
        for arrival in (*case.arrive, *case.later):
            label = arrival.label
            if label not in expect.stages.of:
                continue
            row = found[arrival.mail.subject]
            assert _stage(row) == expect.stages.of[label], (label, row)
            if label in expect.stages.why:
                assert expect.stages.why[label] in row["why"], (label, row["why"])
    if expect.ends:
        found = {row["subject"]: row for row in rows()}
        with closing(connect()) as database:
            ended = wake_up_ends.of(
                database, [row["id"] for row in found.values()], now=world.clock().timestamp()
            )
        for arrival in (*case.arrive, *case.later):
            if arrival.label in expect.ends:
                said = ended[found[arrival.mail.subject]["id"]].said
                assert said.startswith(expect.ends[arrival.label]), (arrival.label, said)
    if expect.wake_ups is not None:
        assert len(wake_up_tasks()) == expect.wake_ups, (wake_up_tasks(), expect.wake_ups)
    if expect.told or expect.not_told:
        assert wake_requests, "no Wake-up ran to be told anything"
        opening = first_message(wake_requests[0])
        for words in expect.told:
            assert words.format(**world.items) in opening, (words, opening[:3000])
        for words in expect.not_told:
            assert words.format(**world.items) not in opening, (words, opening[:3000])
    if expect.sent is not None:
        sent = tuple(str(each.message["To"]) for each in world.fake_google.mailbox(ME).sent)
        assert sent == expect.sent, sent
    _check_arrivals(world, expect)
    if expect.reviewer_told:
        reviews = [json.dumps(b) for b in world.fake_openai.side_requests if is_auto_review_call(b)]
        assert reviews, "Auto Review was never asked"
        for words in expect.reviewer_told:
            assert all(words in review for review in reviews), words
    if expect.prompt or expect.not_prompt:
        assert wake_requests, "no Wake-up ran to be told anything"
        told = prompt_sent(wake_requests[0])
        for words in expect.prompt:
            assert words in told, words
        for words in expect.not_prompt:
            assert words not in told, words
    if expect.answered or expect.not_answered:
        answers = [
            str(part.get("output", ""))
            for body in wake_requests
            for part in body.get("input", [])
            if part.get("type") == "function_call_output"
        ]
        for words in expect.answered:
            assert any(words.format(**world.items) in a for a in answers), (words, answers)
        for words in expect.not_answered:
            assert not any(words in answer for answer in answers), (words, answers)
    with closing(connect()) as database:
        now_open = [item for item in open_items.open_now(database)]
    if expect.open_items is not None:
        assert len(now_open) == expect.open_items, [item.text for item in now_open]
    for wanted in expect.items:
        matches = [item for item in every_item() if wanted.words in item.text]
        assert matches, (wanted.words, [item.text for item in now_open])
        item = matches[-1]
        assert item.status == wanted.status, (wanted, item.status)
        assert item.monitoring == wanted.monitoring, (wanted, item.monitoring)
        if wanted.waiting_on is not None:
            assert item.waiting_on == wanted.waiting_on, (wanted, item.waiting_on)
    if expect.cards is not None:
        cards = shown_and_dismissed(world.rpc)
        assert len(cards) == len(expect.cards), [card["title"] for card in cards]
        added = {item.id for item in now_open} - set(world.items.values())
        for wanted_card in expect.cards:
            card = next((c for c in cards if wanted_card.title in c["title"]), None)
            assert card is not None, (wanted_card, [c["title"] for c in cards])
            if wanted_card.needs_you is not None:
                assert card["needs_you"] == wanted_card.needs_you, (wanted_card, card)
            if wanted_card.item == "added":
                assert card["open_item_id"] in added, (wanted_card, card["open_item_id"])
            elif wanted_card.item is not None:
                assert card["open_item_id"] == world.item(wanted_card.item), wanted_card
            assert card["dismissed"] == wanted_card.dismissed, (wanted_card, card["dismissed"])
            if wanted_card.origin is not None:
                assert card["origin"]["kind"] == wanted_card.origin, (wanted_card, card["origin"])
            if wanted_card.reviews is not None:
                pending = tuple(r["kind"] for r in card["reviews"] if r["status"] == "pending")
                assert pending == wanted_card.reviews, (wanted_card, card["reviews"])
            if wanted_card.waits is not None:
                assert card["task"]["wait_reason"] == wanted_card.waits, (wanted_card, card["task"])
            if wanted_card.withdrawn:
                assert wanted_card.withdrawn in (card["withdrawn_reason"] or ""), card
            if wanted_card.followups is not None:
                assert len(card["followups"]) == wanted_card.followups, card["followups"]


def _check_arrivals(world: World, expect: Expect) -> None:
    """How the case's cards arrived: rang, came quietly, or went as Results."""
    if expect.notices is not None or expect.quiet is not None:
        with closing(connect()) as database:
            [notices] = database.execute(
                "SELECT count(DISTINCT task_id) FROM task_notifications WHERE unasked=1"
            ).fetchone()
            [quiet] = database.execute("SELECT count(*) FROM card_quiet").fetchone()
        assert expect.notices is None or notices == expect.notices, notices
        assert expect.quiet is None or quiet == expect.quiet, quiet
    if expect.results is not None:
        records = world.rpc.call("trail.list", {})["records"]
        went = [record for record in records if record["went_without_card"]]
        assert len(went) == expect.results, records


def shown_and_dismissed(rpc: Rpc) -> list[Json]:
    """Every card of Atlas's work but a connection's review: those Home and Needs you list, and
    those What Atlas did lists as dismissed or withdrawn, as `execution.get` reads each."""
    listed = [c for c in rpc.call("execution.list")["cards"] if c["origin"]["kind"] != "connection"]
    known = {card["id"] for card in listed}
    for gone in rpc.call("trail.dismissed")["cards"]:
        if gone["id"] in known:
            continue
        try:
            card = rpc.call("execution.get", {"task_id": gone["id"]})["card"]
        except RpcError:
            continue
        if card["origin"]["kind"] != "connection":
            listed.append(card)
            known.add(card["id"])
    return listed


def wake_up_tasks() -> set[str]:
    """The tasks a Wake-up ran, by id."""
    with closing(connect()) as database:
        recent = runs.recent(database, toolset="wake_up", limit=200)
        return {run.task_id for run in recent if run.task_id is not None}


def every_item() -> list[open_items.Item]:
    with closing(connect()) as database:
        ids = [row[0] for row in database.execute("SELECT id FROM open_items ORDER BY created_at")]
        return [found for i in ids if (found := open_items.get(database, i)) is not None]


def wait_quiet(world: World) -> None:
    until(lambda: at_rest(world.rpc.call("task.list")["tasks"]) and not deciding())


def stamp() -> float:
    return time.time()
