"""The proof suite's Round, Next check and tidy-up drivers: the round's calls as data, the
Wake-ups it starts, and reads of what each run was told, for the `test_proactive_cases_rounds*`
files."""

import json
import time
from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from atlas import paths
from atlas.store import open_items, runs
from atlas.store.db import connect
from tests.api.atlas_card_results import RESULT
from tests.api.open_item_writes import file_call, to_the_minute
from tests.api.rpc import Rpc
from tests.api.tidy_ups import tidying
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.waits import until

type Json = dict[str, Any]

ROUNDS = "# Doing rounds"
CHECK = "This run follows up Open item"
FAR = 4102444800.0
HUBSPOT_DEAL = {"connection_id": "hubspot-1", "product": "deals", "record": "deal-981"}


def at(hour: int, minute: int = 0, day: int = 9) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=UTC)


def is_round(body: Json) -> bool:
    return ROUNDS in prompt_sent(body)


def is_wake_up(body: Json) -> bool:
    return "## Looking into a change" in prompt_sent(body) and not is_round(body)


def is_check(body: Json) -> bool:
    return CHECK in str(body["input"]) and not is_round(body)


def is_tidy_up(body: Json) -> bool:
    return tidying(body) and not is_wake_up(body)


def first_message(body: Json) -> str:
    return str(conversation(body)[0]["content"])


def openings(fake: FakeOpenAI, which: Callable[[Json], bool] = is_round) -> list[str]:
    """Each run's first message that `which` picks, in the order they began."""
    return [
        first_message(body)
        for body in fake.requests
        if which(body)
        and not any(part.get("type") == "function_call_output" for part in body["input"])
    ]


def answers(fake: FakeOpenAI, which: Callable[[Json], bool]) -> list[Json]:
    """What each tool call of the latest request `which` picks answered, in order."""
    picked = [body for body in fake.requests if which(body)]
    sent: list[Json] = picked[-1]["input"] if picked else []
    return [
        json.loads(str(part["output"]))
        for part in sent
        if part.get("type") == "function_call_output"
    ]


def wake_up_runs() -> list[str]:
    """The tasks Wake-ups ran, by id."""
    with closing(connect()) as database:
        return sorted(
            {str(run.task_id) for run in runs.recent(database, toolset="wake_up", limit=200)}
        )


def rounds_ended() -> bool:
    with closing(connect()) as database:
        return all(
            row[0] in {"completed", "failed", "stopped"}
            for row in database.execute(
                "SELECT t.status FROM rounds r JOIN tasks t ON t.id=r.task_id"
            )
        )


def nothing_running(rpc: Rpc) -> bool:
    return not any(t["status"] in {"ready", "running"} for t in rpc.call("task.list")["tasks"])


def item_now(item: str) -> open_items.Item:
    with closing(connect()) as database:
        found = open_items.get(database, item)
    assert found is not None
    return found


def an_item(label: str, text: str, sources: tuple[Json, ...] = ()) -> str:
    """An open item Atlas's own work kept earlier, by its id."""
    with closing(connect()) as database:
        return open_items.add(
            database,
            {
                "goal_key": label,
                "text": text,
                "done_when": "It is over.",
                "next": "Read the latest words.",
                "waiting_on": "user",
                "check_at": FAR,
                **({"source_refs": list(sources)} if sources else {}),
            },
            evidence="Seen earlier.",
            task_id="",
            now=time.time(),
        ).id


def change_item(item: str, how: str) -> None:
    """The item closed, or the user paused or stopped following it."""
    with closing(connect()) as database:
        found = open_items.get(database, item)
        assert found is not None
        if how == "closed":
            open_items.change(
                database, item, found.revision, {}, evidence="It is over.", task_id="",
                now=time.time(), resolution="fulfilled",
            )  # fmt: skip
        else:
            open_items.change(
                database, item, found.revision,
                {"monitoring": how, "inactive_reason": f"The user {how} it."},
                evidence=f"The user {how} it.", task_id="", now=time.time(),
            )  # fmt: skip


def settings(extra: str) -> None:
    kept = paths.config_file().read_text() if paths.config_file().exists() else ""
    paths.config_file().write_text(kept + extra)


# The Round's Wake-ups.


@dataclass(frozen=True)
class Start:
    """The round's StartWakeUp for the item labelled `item` (one no item has: unknown)."""

    item: str
    why: str = "Something moved in the deal."
    sources: tuple[Json, ...] = ()


@dataclass(frozen=True)
class SetCheck:
    """The round's UpdateOpenItems write of the item's Next check: now, an hour ago, or 09:30."""

    item: str
    when: Literal["now", "past", "later"]


type RoundCall = Start | SetCheck

# What a started Wake-up does: ends quietly, publishes a card, asks the user, or keeps working
# until the round's answers are read.
type Does = Literal["quiet", "card", "ask", "hold"]


@dataclass(frozen=True)
class RoundCase:
    id: str
    items: Mapping[str, str]
    calls: tuple[RoundCall, ...]
    # Each call's answer: started, waiting, kept (a later check), or words of its refusal.
    answered: tuple[str, ...]
    does: Mapping[str, Does] = field(default_factory=dict[str, Does])
    # Before the round: items closed, paused or stopped, and the item worked on by an earlier
    # round's Wake-up still running or waiting on the user's answer.
    changed: Mapping[str, str] = field(default_factory=dict[str, str])
    busy: tuple[str, Literal["running", "asking"]] | None = None
    # Applied while the round is at work, before its first call: proactivity off or a full queue.
    during: str = ""
    sources: Mapping[str, tuple[Json, ...]] = field(default_factory=dict[str, tuple[Json, ...]])
    wake_ups: int = 0
    # Items whose Wake-up from this round is held at pickup while the work before it runs.
    held: tuple[str, ...] = ()
    # Words each item's Wake-up's first message holds.
    told: Mapping[str, tuple[str, ...]] = field(default_factory=dict[str, tuple[str, ...]])
    # Words the next round's first message holds about each item's Wake-up.
    next_round: Mapping[str, tuple[str, ...]] = field(default_factory=dict[str, tuple[str, ...]])
    # Cards on Needs you after, by the item each names.
    cards: tuple[str, ...] = ()
    # While the started Wake-ups still work: an item closed, or proactivity switched off.
    then: tuple[str, str] | None = None


def round_call(made: RoundCall, ids: Mapping[str, str]) -> ToolCall:
    item = ids.get(made.item, made.item)
    if isinstance(made, Start):
        return ToolCall(
            "StartWakeUp", {"open_item": item, "why": made.why, "sources": list(made.sources)}
        )
    when: object = {
        "now": "now",
        "past": to_the_minute(at(8).timestamp()),
        "later": to_the_minute(at(9, 30).timestamp()),
    }[made.when]
    edit = {
        "action": "edit",
        "id": item,
        "check_at": when,
        "evidence": "The reply is three days overdue.",
    }
    return ToolCall("UpdateOpenItems", file_call(edit))


def for_item(item: str) -> Callable[[Json], bool]:
    return lambda body: is_wake_up(body) and item in first_message(body)


def scripted_wake(fake: FakeOpenAI, item: str, does: Does, hold: Hold) -> None:
    route = for_item(item)
    if does == "card":
        card = {**RESULT, "title": "The deal moved on", "open_item": item}
        fake.reply(ToolCall("PublishResultCard", card), when=route)
        fake.reply("Told the user.", when=route)
    elif does == "ask":
        asked = {
            "questions": [{"question": "Send it today?", "options": ["Yes", "No"]}],
            "open_item": item,
        }
        fake.reply(ToolCall("AskUserQuestion", asked), when=route)
    elif does == "hold":
        fake.reply(hold, "Worked it through.", when=route)
    else:
        fake.reply("Looked into it; nothing for the user.", when=route)


def busy_with(fake: FakeOpenAI, rpc: Rpc, clock: MovableClock, item: str, how: str) -> Hold:
    """An earlier round at 09:00 started a Wake-up on `item`, still running or asking the user."""
    working = Hold()
    fake.reply(round_call(Start(item), {}), when=is_round)
    fake.reply(ToolCall("WriteRoundNote", {"note": "Started one."}), when=is_round)
    scripted_wake(fake, item, "hold" if how == "running" else "ask", working)
    clock.now = at(9)
    if how == "running":
        working.wait_reached()
    else:
        until(lambda: any(c["needs_you"] for c in rpc.call("execution.list")["cards"]))
    until(rounds_ended)
    return working
