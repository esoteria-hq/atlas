"""Proof suite, Next checks: an item's Next check runs at its time and not before, its card's
origin is the check; a failed check tries again 15 minutes later, doubling, and once its failure
repeats its item gets one stuck card, which a later quiet check takes away; Pause and Stop hold
it, Resume looks again now, Bring back runs it; a Next check that came while the engine was off
starts its Wake-up at the engine's next pass, with no round
(docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md)."""

from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal

import pytest

from atlas import config
from atlas.store import heartbeat_file
from tests.api.atlas_card_results import RESULT
from tests.api.loop_passes import Passes
from tests.api.open_item_steps import into_an_ask_box, perform
from tests.api.open_item_writes import to_the_minute
from tests.api.proactive_cases_rounds import (
    Json,
    at,
    is_check,
    is_round,
    item_now,
    nothing_running,
    openings,
)
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_coordinator_call
from tests.waits import quiet_for, until


@pytest.fixture
def clock() -> MovableClock:
    # Night in UTC, so the engine's first pass has no round to do.
    return MovableClock(at(3))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rounds", "tidy_up"}}


@dataclass(frozen=True)
class CheckCase:
    id: str
    # The item's Next check, minutes after 03:00.
    due: int
    # Each clock move (minutes after 03:00) and whether the check has run by then, counted.
    moves: tuple[tuple[int, int], ...]
    # What each check run does: quiet, a card, a question, or a failure.
    does: tuple[Literal["quiet", "card", "ask", "fail"], ...] = ("quiet",)
    # What the user did before the check came due: paused, stopped or closed its item.
    before: str = ""
    # After the moves: the item's tracking and its Next check, minutes after the last move (None:
    # none), and the cards on it.
    monitoring: str = "active"
    next_check_in: float | None | Literal["kept"] = "kept"
    cards: int = 0
    # The item's one stuck card for checks whose failure repeats.
    stuck: int = 0


def check_cases() -> list[CheckCase]:
    cases = [
        CheckCase("not-before-its-time", 60, ((59, 0),), next_check_in="kept"),
        CheckCase("at-its-time", 60, ((60, 1),), next_check_in=None),
        CheckCase("long-after-its-time", 60, ((60 * 5, 1),), next_check_in=None),
        CheckCase(
            "once-however-often-the-clock-moves",
            60,
            ((60, 1), (90, 1), (120, 1)),
            next_check_in=None,
        ),  # fmt: skip
        CheckCase(
            "a-card-from-its-check", 60, ((60, 1),), does=("card",), cards=1, next_check_in=None
        ),  # fmt: skip
        CheckCase("a-question-from-its-check", 60, ((60, 1),), does=("ask",), cards=1),
        CheckCase("paused-never-runs", 60, ((120, 0),), before="paused", monitoring="paused"),
        CheckCase("stopped-never-runs", 60, ((120, 0),), before="stopped", monitoring="stopped"),
        CheckCase("closed-never-runs", 60, ((120, 0),), before="closed", next_check_in=None),
        CheckCase(
            "failed-tries-again-in-15-minutes", 60, ((60, 1),), does=("fail",), next_check_in=15
        ),  # fmt: skip
        CheckCase(
            "failed-twice-tries-again-in-30-minutes",
            60,
            ((60, 1), (75, 2)),
            does=("fail", "fail"),
            next_check_in=30,
            stuck=1,
        ),  # fmt: skip
        CheckCase(
            "failed-three-times-tries-again-in-an-hour",
            60,
            ((60, 1), (75, 2), (105, 3)),
            does=("fail", "fail", "fail"),
            next_check_in=60,
            stuck=1,
        ),  # fmt: skip
        CheckCase(
            "failed-twice-then-quiet-takes-its-card-away",
            60,
            ((60, 1), (75, 2), (105, 3)),
            does=("fail", "fail", "quiet"),
            next_check_in=None,
        ),  # fmt: skip
        CheckCase(
            "a-retry-not-before-its-15-minutes",
            60,
            ((60, 1), (74, 1)),
            does=("fail",),
            next_check_in=1,
        ),  # fmt: skip
        CheckCase(
            "failed-then-quiet-waits-for-news",
            60,
            ((60, 1), (75, 2)),
            does=("fail", "quiet"),
            next_check_in=None,
        ),  # fmt: skip
    ]
    return cases


def _tracked(fake: FakeOpenAI, rpc: Rpc, due: float) -> str:
    session = rpc.call("session.create")["session_id"]
    added = {
        "action": "add",
        "goal_key": "acme-po",
        "text": "Pricing sent to Acme; their PO is owed.",
        "done_when": "Acme's PO has arrived.",
        "next": "Chase the PO.",
        "waiting_on": "them",
        "check_at": due,
        "evidence": "The user asked to track Acme's PO.",
    }
    item = str(perform(fake, rpc, session, added)["item"]["id"])
    into_an_ask_box(session)
    return item


def _check_does(fake: FakeOpenAI, item: str, does: str) -> None:
    if does == "card":
        card = {**RESULT, "title": "Acme's PO is late", "open_item": item}
        fake.reply(ToolCall("PublishResultCard", card), when=is_check)
        fake.reply("Told the user.", when=is_check)
    elif does == "ask":
        asked = {
            "questions": [{"question": "Chase Acme today?", "options": ["Yes", "No"]}],
            "open_item": item,
        }
        fake.reply(ToolCall("AskUserQuestion", asked), when=is_check)
    elif does == "fail":
        fake.fail(400, "invalid_request_error", when=is_check)
    else:
        fake.reply("Nothing has changed; stay quiet.", when=is_check)


def users_change(fake: FakeOpenAI, rpc: Rpc, item: str, how: str) -> None:
    """The user, in their chat, closes the item or pauses or stops following it."""
    session = rpc.call("session.create")["session_id"]
    if how == "closed":
        change = {"action": "resolve", "id": item, "resolution": "fulfilled", "evidence": "Paid."}
    else:
        change = {
            "action": "edit",
            "id": item,
            "monitoring": how,
            "inactive_reason": f"The user {how} it.",
            "evidence": f"The user {how} it.",
        }
    perform(fake, rpc, session, change)


def card_on(rpc: Rpc, item: str) -> Json | None:
    return next((c for c in rpc.call("execution.list")["cards"] if c["open_item_id"] == item), None)


@pytest.fixture
def check_passes(monkeypatch: pytest.MonkeyPatch) -> Passes:
    """The passes that start each due Next check."""
    return Passes(monkeypatch, "atlas.proactive.next_check_wakes.start_due")


def settled(check_passes: Passes, rpc: Rpc) -> None:
    """Two whole passes since the clock moved have had their chance to start a check, and what
    they started has run: a check started twice shows in the count after."""
    check_passes.wait(more=3)
    until(lambda: nothing_running(rpc))


def checks_run(fake: FakeOpenAI, item: str) -> int:
    return len([o for o in openings(fake, is_check) if item in o])


@pytest.mark.parametrize("case", [pytest.param(c, id=c.id) for c in check_cases()])
def test_an_items_next_check_runs_at_its_time(
    case: CheckCase, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, check_passes: Passes
) -> None:
    start = clock.now
    due = to_the_minute((start + timedelta(minutes=case.due)).timestamp())
    item = _tracked(fake_openai, rpc, due)
    if case.before:
        users_change(fake_openai, rpc, item, case.before)
    for does in case.does:
        _check_does(fake_openai, item, does)
    for minutes, ran in case.moves:
        clock.now = start + timedelta(minutes=minutes)
        if ran:
            until(lambda ran=ran: checks_run(fake_openai, item) >= ran and nothing_running(rpc))
        settled(check_passes, rpc)
        assert checks_run(fake_openai, item) == ran, (minutes, ran)
    found = item_now(item)
    assert found.monitoring == case.monitoring, found
    if case.next_check_in == "kept":
        assert found.check_at == due
    elif case.next_check_in is None:
        assert found.check_at is None, found
    else:
        last = (start + timedelta(minutes=case.moves[-1][0])).timestamp()
        assert found.check_at is not None
        wanted = last + case.next_check_in * 60
        assert abs(found.check_at - wanted) < 61, found.check_at - last
    on_it = [c for c in rpc.call("execution.list")["cards"] if c["open_item_id"] == item]
    stuck = [c for c in on_it if c["origin"]["kind"] == "follow" and c["stuck_fix"] == "try_again"]
    assert len(stuck) == case.stuck, on_it
    assert [c["origin"]["kind"] for c in on_it if c not in stuck] == ["check"] * case.cards, on_it
    # A check's card goes straight to the user, and its failure retries by itself: no
    # Coordinator is asked about either.
    assert not any(is_coordinator_call(each) for each in fake_openai.side_requests)


# The tidy-up.


@dataclass(frozen=True)
class ActCase:
    id: str
    # What the check does when it comes due: a result card or a question.
    does: Literal["card", "ask"]
    # The user's acts on its card, in order: an execution.attention action, `stop` (Stop on its
    # work) or `bring_back` (What Atlas did's Bring back); one refused ends with `!words`.
    acts: tuple[str, ...]
    runs: int
    monitoring: str
    # Words the last check's request holds, saying why it ran.
    told: str = ""


def act_cases() -> list[ActCase]:
    return [
        ActCase("stop-on-its-question-pauses-the-item", "ask", ("stop",), 1, "paused"),
        ActCase(
            "stop-then-resume-looks-again-now",
            "ask",
            ("stop", "resume_tracking"),
            2,
            "active",
            "The user resumed",
        ),
        ActCase("pause-on-its-card", "card", ("pause_tracking",), 1, "paused"),
        ActCase("stop-tracking-on-its-card", "card", ("stop_tracking",), 1, "stopped"),
        ActCase(
            "pause-then-resume-looks-again-now",
            "card",
            ("pause_tracking", "resume_tracking"),
            2,
            "active",
            "The user resumed",
        ),
        ActCase(
            "stop-tracking-then-resume-looks-again-now",
            "card",
            ("stop_tracking", "resume_tracking"),
            2,
            "active",
            "The user resumed",
        ),
        ActCase(
            "resume-while-followed-is-refused",
            "card",
            ("resume_tracking!already following",),
            1,
            "active",
        ),
        ActCase(
            "dismissing-its-question-keeps-the-item-followed", "ask", ("dismiss",), 1, "active"
        ),
        ActCase(
            "bringing-back-a-dismissed-question-looks-again-now",
            "ask",
            ("dismiss", "bring_back"),
            2,
            "active",
            "The user brought back",
        ),
        ActCase(
            "bringing-back-a-dismissed-result-shows-it-again",
            "card",
            ("dismiss", "bring_back"),
            1,
            "active",
        ),
        ActCase(
            "bringing-back-a-card-never-dismissed-is-refused",
            "card",
            ("bring_back!isn't dismissed",),
            1,
            "active",
        ),
    ]


@pytest.mark.parametrize("case", [pytest.param(c, id=c.id) for c in act_cases()])
def test_the_users_acts_on_a_checks_card(
    case: ActCase, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, check_passes: Passes
) -> None:
    start = clock.now
    item = _tracked(fake_openai, rpc, to_the_minute((start + timedelta(minutes=60)).timestamp()))
    _check_does(fake_openai, item, case.does)
    fake_openai.reply("Nothing has changed; stay quiet.", when=is_check)
    clock.now = start + timedelta(minutes=60)
    card = until(lambda: nothing_running(rpc) and card_on(rpc, item))
    # The user acts a few minutes after the card came, never in the check's own second.
    clock.now += timedelta(minutes=5)
    for act in case.acts:
        name, _, refused = act.partition("!")
        asked = {}
        if case.does == "ask" and name == "dismiss":
            waiting = rpc.call("task.questions", {"task_id": card["id"]})
            asked = {"question_id": waiting["question_id"], "question_task_id": card["id"]}
        try:
            if name == "stop":
                rpc.call("task.stop", {"task_id": card["id"]})
            elif name == "bring_back":
                rpc.call("trail.bring_back", {"card": "atlas", "id": card["id"]})
            else:
                rpc.call("execution.attention", {"task_id": card["id"], "action": name, **asked})
        except RpcError as error:
            assert refused and refused in str(error), (act, error)
        else:
            assert not refused, f"{act} was not refused"
    # The scheduler's next look.
    clock.now += timedelta(minutes=1)
    if case.runs > 1:
        until(lambda: checks_run(fake_openai, item) >= case.runs and nothing_running(rpc))
    clock.now = start + timedelta(days=2)
    settled(check_passes, rpc)
    assert checks_run(fake_openai, item) == case.runs
    assert item_now(item).monitoring == case.monitoring
    if case.told:
        last = [body for body in fake_openai.requests if is_check(body)][-1]
        assert case.told in str(last["input"]), str(last["input"])[:3000]
    assert not any(is_coordinator_call(each) for each in fake_openai.side_requests)


# A Next check that came while nothing ran: the engine was off.


@pytest.mark.parametrize("overdue_hours", [1, 39])
def test_an_overdue_next_check_starts_a_wake_up_at_the_next_pass_with_no_round(
    overdue_hours: int, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    from tests.api.test_rounds_close_the_day import strand

    config.save_rep_timezone("UTC")
    heartbeat_file.add("Watch for any charge over $100")
    item = _tracked(fake_openai, rpc, (clock() + timedelta(days=3)).timestamp())
    strand(item, (clock() - timedelta(hours=overdue_hours)).timestamp())
    fake_openai.reply("Nothing has changed; stay quiet.", when=is_check)

    # 03:01, night: no round comes, and none is needed.
    clock.now += timedelta(minutes=1)

    until(lambda: checks_run(fake_openai, item) == 1 and nothing_running(rpc))
    assert quiet_for(0.6, lambda: checks_run(fake_openai, item) > 1)
    assert openings(fake_openai, is_round) == []
    assert item_now(item).check_at is None
