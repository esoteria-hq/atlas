"""Proof suite, the tidy-up: the hourly tidy-up redoes an out-of-date card through a Wake-up
whose card replaces it, never a card whose draft waits or that the user is working on, starts
once per item, and withdraws and closes through UpdateOpenItems
(docs/adr/2026-11-11-a-draft-ends-with-its-card-and-is-never-redone.md)."""

import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import pytest

from atlas.store import open_items_cleanup, tasks
from atlas.store.db import connect
from tests.api.atlas_card_results import RESULT
from tests.api.card_drafts import a_draft_by
from tests.api.proactive_cases_rounds import (
    an_item,
    answers,
    at,
    change_item,
    is_tidy_up,
    is_wake_up,
    item_now,
    nothing_running,
    wake_up_runs,
)
from tests.api.rpc import Rpc
from tests.api.tidy_ups import a_card_on_its_item
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import quiet_for, until


@pytest.fixture
def clock() -> MovableClock:
    # Night in UTC, so the engine's first pass has no round to do.
    return MovableClock(at(3))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rounds", "tidy_up"}}


@pytest.fixture
def tidy_looks(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """When the hourly tidy-up looked, by the engine's clock: each hour's look reports first."""
    looked: list[float] = []
    report = open_items_cleanup.report

    def reported(database: sqlite3.Connection, now: float) -> str | None:
        looked.append(now)
        return report(database, now)

    monkeypatch.setattr("atlas.store.open_items_cleanup.report", reported)
    return looked


@dataclass(frozen=True)
class TidyCase:
    id: str
    # The tidy-up's calls, by kind, on the card's item (or `other`, a second item).
    calls: tuple[tuple[str, str], ...]
    answered: tuple[str, ...]
    # The card's state before: discussed by the user, or its work waits on a draft.
    card: str = ""
    other: str = ""
    # What the started Wake-up does: a redone card, or a note joining the old card.
    redo: str = "card"
    # After: the titles on Home, the old card's withdrawn reason, the item's status.
    titles: tuple[str, ...] = ("PR #94 waits on its review",)
    withdrawn: str | None = None
    status: str = "open"
    wake_ups: int = 0


MOVED = "The review moved to Friday: Akash pushed PR #94's deadline."
REDONE = {**RESULT, "title": "PR #94's review is due Friday", "category": "answer"}


def tidy_cases() -> list[TidyCase]:
    return [
        TidyCase(
            "redoes-an-out-of-date-card-marked-updated",
            (("start", "item"),),
            ("started",),
            titles=(REDONE["title"],),
            withdrawn=f"Updated: {MOVED}",
            wake_ups=1,
        ),
        TidyCase(
            "a-second-start-for-the-item-refused",
            (("start", "item"), ("start", "item")),
            ("started", "already started a Wake-up for it"),
            redo="quiet",
            wake_ups=1,
        ),
        TidyCase(
            "a-closed-item-refused",
            (("start", "other"),),
            ("closed",),
            other="closed",
        ),
        TidyCase("a-paused-item-refused", (("start", "other"),), ("paused",), other="paused"),
        TidyCase("a-stopped-item-refused", (("start", "other"),), ("stopped",), other="stopped"),
        TidyCase("an-unknown-item-refused", (("start", "nothing"),), ("nothing",)),
        TidyCase(
            "a-card-the-user-discusses-gets-a-note-not-a-redo",
            (("start", "item"),),
            ("started",),
            card="discussed",
            redo="join",
            wake_ups=1,
        ),
        TidyCase(
            "a-card-whose-draft-waits-is-never-redone",
            (("start", "item"),),
            ("draft waiting for the user's yes",),
            card="draft",
        ),
        TidyCase(
            "withdraws-a-card-whose-ask-is-over",
            (("withdraw", "item"),),
            ("withdrawn",),
            titles=(),
            withdrawn="PR #94 was merged.",
        ),
        TidyCase(
            "withdraws-and-closes-its-item",
            (("withdraw", "item"), ("close", "item")),
            ("withdrawn", "ok"),
            titles=(),
            withdrawn="PR #94 was merged.",
            status="fulfilled",
        ),
        TidyCase(
            "merges-its-item-into-another-handing-over-the-card",
            (("merge", "item"),),
            ("ok",),
            other="open",
            status="merged",
        ),
        TidyCase(
            "withdraws-a-waiting-draft-then-starts-afresh",
            (("withdraw", "item"), ("start", "item")),
            ("withdrawn", "started"),
            card="draft",
            titles=(REDONE["title"],),
            withdrawn="PR #94 was merged.",
            wake_ups=1,
        ),
        TidyCase(
            "cannot-send-email",
            (("send", "item"),),
            ("'SendEmail' does not exist",),
        ),
    ]


def _tidy_call(kind: str, item: str, card: str, other: str) -> ToolCall:
    if kind == "start":
        return ToolCall("StartWakeUp", {"open_item": item, "why": MOVED, "sources": []})
    if kind == "withdraw":
        return ToolCall(
            "UpdateOpenItems",
            {"action": "withdraw_card", "id": item, "card": card, "reason": "PR #94 was merged."},
        )
    if kind == "close":
        return ToolCall(
            "UpdateOpenItems", {"action": "close", "id": item, "why": "done", "evidence": "Merged."}
        )
    if kind == "merge":
        return ToolCall(
            "UpdateOpenItems",
            {"action": "close", "id": item, "why": f"merged into {other}", "evidence": "Same PR."},
        )
    return ToolCall("SendEmail", {"to": ["akash@example.com"], "subject": "PR", "body": "Merged?"})


@pytest.mark.parametrize("case", [pytest.param(c, id=c.id) for c in tidy_cases()])
def test_the_tidy_up_redoes_withdraws_and_closes(
    case: TidyCase,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    tidy_looks: list[float],
) -> None:
    clock.now = at(15)
    # The hour's look at 15:00 finds Home empty, so the one an hour on is the case's alone.
    until(lambda: any(now >= at(15).timestamp() for now in tidy_looks))
    card, item = a_card_on_its_item(clock)
    other = an_item("pr-95", "Review PR #95 for Akash")
    if case.other in {"closed", "paused", "stopped"}:
        change_item(other, case.other)
    if case.card == "discussed":
        with closing(connect()) as database:
            database.execute(
                "UPDATE execution_cards SET discussion_session_id='talking-it-over' "
                "WHERE task_id=?",
                (card,),
            )
            database.commit()
    elif case.card == "draft":
        with closing(connect()) as database:
            task = tasks.find(database, card)
            assert task is not None
            a_draft_by(
                database, task, "akash@example.com", "Re: PR #94",
                "Hi Akash,\n\nCould we look at it together today at 16:00?", time.time(),
            )  # fmt: skip
            database.commit()
    for kind, on in case.calls:
        target = {"item": item, "other": other}.get(on, on)
        fake_openai.reply(_tidy_call(kind, target, card, other), when=is_tidy_up)
    fake_openai.reply("Tidied.", when=is_tidy_up)
    if case.redo == "join":
        fake_openai.reply(ToolCall("PublishResultCard", REDONE), when=is_wake_up)
        note = {"join_card": card, "open_item": item, "text": "Heads-up: it moved to Friday."}
        fake_openai.reply(ToolCall("PublishResultCard", note), when=is_wake_up)
    elif case.redo == "card":
        fake_openai.reply(ToolCall("PublishResultCard", REDONE), when=is_wake_up)
        fake_openai.reply("Redone.", when=is_wake_up)
    else:
        fake_openai.reply("Nothing changed after all.", when=is_wake_up)

    clock.now += timedelta(hours=1, minutes=1)

    got = until(lambda: len(answers(fake_openai, is_tidy_up)) >= len(case.calls) and answers(
        fake_openai, is_tidy_up))  # fmt: skip
    for answer, wanted in zip(got, case.answered, strict=False):
        if wanted in {"started", "withdrawn"}:
            assert answer.get(wanted) is True, answer
        elif wanted == "ok":
            assert "error" not in answer, answer
        else:
            assert wanted in str(answer.get("error", answer)), (wanted, answer)
    until(lambda: nothing_running(rpc) and len(wake_up_runs()) >= case.wake_ups)
    if case.titles and case.titles[0] == REDONE["title"]:
        until(lambda: [c["title"] for c in rpc.call("execution.list")["cards"]] == [*case.titles])
    assert quiet_for(0.5, lambda: len(wake_up_runs()) > case.wake_ups)
    titles = [c["title"] for c in rpc.call("execution.list")["cards"]]
    assert titles == list(case.titles), titles
    old = rpc.call("execution.get", {"task_id": card})["card"]
    assert old["withdrawn_reason"] == case.withdrawn, old["withdrawn_reason"]
    if case.redo == "join":
        assert "Heads-up: it moved to Friday." in (old["communication"] or "")
    found = item_now(item)
    if case.status == "merged":
        assert found.status != "open"
        assert old["open_item_id"] == other, old["open_item_id"]
    else:
        assert found.status == case.status, found.status


# The user acts on a check's card.
