"""The Round's proof suite: its rows and their drivers, which
tests/api/test_proactive_cases_rounds_*.py run, one file a table."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

import pytest

from atlas import config, paths
from atlas.store import heartbeat_file
from tests.api.loop_passes import engine_passes
from tests.api.open_item_writes import to_the_minute
from tests.api.proactive_cases_rounds import (
    HUBSPOT_DEAL,
    RoundCase,
    SetCheck,
    Start,
    an_item,
    answers,
    at,
    busy_with,
    change_item,
    first_message,
    for_item,
    is_round,
    is_wake_up,
    nothing_running,
    openings,
    round_call,
    rounds_ended,
    scripted_wake,
    settings,
    wake_up_runs,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.waits import quiet_for, until


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(3))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rounds", "tidy_up"}}


ACME = {"acme": "Acme's deal waits on its contract."}
TWO = {**ACME, "pilot": "Acme's pilot needs a sign-off."}


def starting_cases() -> list[RoundCase]:
    acme, two = ACME, TWO
    refusals = [
        RoundCase(f"refused-{how}", acme, (Start("acme"),), (how,), changed={"acme": how})
        for how in ("closed", "paused", "stopped")
    ]
    return [
        RoundCase(
            "starts-a-wake-up-told-its-item-and-why",
            acme,
            (Start("acme", "Acme's deal moved to Contract sent.", (HUBSPOT_DEAL,)),),
            ("started",),
            wake_ups=1,
            told={
                "acme": (
                    "Not a message from the user",
                    "Acme's deal moved to Contract sent.",
                    "hubspot-1",
                    "deal-981",
                )
            },
        ),
        RoundCase(
            "its-wake-ups-card-goes-to-the-user-on-its-item",
            acme,
            (Start("acme"),),
            ("started",),
            does={"acme": "card"},
            wake_ups=1,
            cards=("acme",),
        ),
        RoundCase(
            "its-wake-ups-question-goes-to-the-user-on-its-item",
            acme,
            (Start("acme"),),
            ("started",),
            does={"acme": "ask"},
            wake_ups=1,
            cards=("acme",),
        ),
        RoundCase(
            "two-items-two-wake-ups",
            {**two, "globex": "Globex's renewal is due."},
            (Start("acme"), Start("globex")),
            ("started", "started"),
            wake_ups=2,
        ),
        RoundCase(
            "second-start-for-an-item-refused",
            acme,
            (Start("acme"), Start("acme")),
            ("started", "already started a Wake-up for it"),
            wake_ups=1,
        ),
        *refusals,
    ]


def busy_cases() -> list[RoundCase]:
    acme, two = ACME, TWO
    return [
        RoundCase("unknown-item-refused", acme, (Start("no-such-item"),), ("no-such-item",)),
        RoundCase(
            "while-its-wake-up-runs-a-second-is-held-then-runs",
            acme,
            (Start("acme"),),
            ("waiting",),
            busy=("acme", "running"),
            wake_ups=2,
            held=("acme",),
        ),
        RoundCase(
            "refused-while-its-wake-up-waits-on-the-users-answer",
            acme,
            (Start("acme"),),
            ("already being worked on",),
            busy=("acme", "asking"),
            wake_ups=1,
        ),
        RoundCase(
            "another-item-starts-while-one-is-worked-on",
            two,
            (Start("pilot"),),
            ("started",),
            busy=("acme", "running"),
            wake_ups=2,
        ),
        RoundCase(
            "refused-with-proactivity-off",
            acme,
            (Start("acme"),),
            ("proactivity is off",),
            during="proactivity:\n  enabled: false\n",
        ),
        RoundCase(
            "refused-with-a-full-queue",
            acme,
            (Start("acme"),),
            ("queue is full",),
            during="execution:\n  queued_tasks: 1\n",
        ),
        RoundCase(
            "a-second-on-the-same-thread-waits-then-starts",
            two,
            (Start("acme", sources=(HUBSPOT_DEAL,)), Start("pilot", sources=(HUBSPOT_DEAL,))),
            ("started", "started"),
            does={"acme": "hold"},
            held=("pilot",),
            wake_ups=2,
        ),
        RoundCase(
            "on-different-threads-both-start",
            two,
            (
                Start("acme", sources=(HUBSPOT_DEAL,)),
                Start("pilot", sources=({**HUBSPOT_DEAL, "record": "deal-982"},)),
            ),
            ("started", "started"),
            does={"acme": "hold"},
            wake_ups=2,
        ),
    ]


def check_and_next_round_cases() -> list[RoundCase]:
    acme, two = ACME, TWO
    return [
        RoundCase(
            "setting-a-check-to-now-is-refused-for-start-wake-up",
            acme,
            (SetCheck("acme", "now"),),
            ("StartWakeUp",),
        ),
        RoundCase(
            "setting-a-check-already-passed-is-refused-for-start-wake-up",
            acme,
            (SetCheck("acme", "past"),),
            ("StartWakeUp",),
        ),
        RoundCase(
            "setting-a-check-for-later-is-kept", acme, (SetCheck("acme", "later"),), ("kept",)
        ),
        RoundCase(
            "a-held-wake-up-ends-when-its-item-closes",
            two,
            (Start("acme", sources=(HUBSPOT_DEAL,)), Start("pilot", sources=(HUBSPOT_DEAL,))),
            ("started", "started"),
            does={"acme": "hold"},
            held=("pilot",),
            then=("pilot", "closed"),
            wake_ups=1,
            next_round={"pilot": ("stopped", "its Open item was closed")},
        ),
        RoundCase(
            "a-held-wake-up-waits-through-proactivity-off",
            two,
            (Start("acme", sources=(HUBSPOT_DEAL,)), Start("pilot", sources=(HUBSPOT_DEAL,))),
            ("started", "started"),
            does={"acme": "hold"},
            held=("pilot",),
            then=("pilot", "off"),
            wake_ups=2,
            next_round={"pilot": ("done quietly, no card",)},
        ),
        RoundCase(
            "the-next-round-hears-a-wake-up-asked-the-user",
            acme,
            (Start("acme", "Acme's deal moved."),),
            ("started",),
            does={"acme": "ask"},
            wake_ups=1,
            cards=("acme",),
            next_round={"acme": ("Acme's deal moved.",)},
        ),
        RoundCase(
            "the-next-round-hears-a-quiet-wake-up-ended-quietly",
            acme,
            (Start("acme", "Acme's deal moved."),),
            ("started",),
            wake_ups=1,
            next_round={"acme": ("Acme's deal moved.", "done quietly, no card")},
        ),
        RoundCase(
            "the-next-round-hears-a-wake-up-ended-with-a-card",
            acme,
            (Start("acme", "Acme's deal moved."),),
            ("started",),
            does={"acme": "card"},
            wake_ups=1,
            cards=("acme",),
            next_round={"acme": ("Acme's deal moved.", "done, with a card for the user")},
        ),
    ]


def round_cases() -> list[RoundCase]:
    return starting_cases() + busy_cases() + check_and_next_round_cases()


def _status_of(rpc: Rpc, task_id: str) -> str:
    return str(rpc.call("task.list", {"task_id": task_id})["tasks"][0]["status"])


def run_round_case(case: RoundCase, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock) -> None:
    """One row of the Round's tables, through the whole engine on a moved clock."""
    settings("proactivity:\n  rounds:\n    day_start_hour: 8\n    day_end_hour: 20\n")
    config.save_rep_timezone("UTC")
    heartbeat_file.add("Watch for any charge over $100")
    ids = {
        label: an_item(label, text, case.sources.get(label, ()))
        for label, text in case.items.items()
    }
    for label, how in case.changed.items():
        change_item(ids[label], how)
    earlier = (
        busy_with(fake_openai, rpc, clock, ids[case.busy[0]], case.busy[1]) if case.busy else None
    )
    before_rounds = len(openings(fake_openai))
    reading, holding = Hold(), Hold()
    for number, made in enumerate(case.calls):
        parts = (
            (reading, round_call(made, ids))
            if number == 0 and case.during
            else (round_call(made, ids),)
        )
        fake_openai.reply(*parts, when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Went over the items."}), when=is_round)
    for label, item in ids.items():
        scripted_wake(fake_openai, item, case.does.get(label, "quiet"), holding)
    try:
        clock.now = at(10) if case.busy else at(9)
        if case.during:
            reading.wait_reached()
            settings(case.during)
            reading.release()
        until(lambda: len(openings(fake_openai)) > before_rounds and rounds_ended())
        got = answers(fake_openai, is_round)
        held = [
            str(answer["task_id"])
            for made, answer in zip(case.calls, got, strict=False)
            if made.item in case.held and answer.get("started")
        ]
        assert len(held) == len(case.held), got
        assert quiet_for(0.3, lambda: any(task in wake_up_runs() for task in held))
        if case.then is not None:
            label, how = case.then
            if how == "off":
                settings("proactivity:\n  enabled: false\n")
            else:
                change_item(ids[label], how)
    finally:
        holding.release()
        if earlier is not None:
            earlier.release()
    assert len(got) == len(case.answered), got
    for answer, wanted in zip(got, case.answered, strict=True):
        if wanted == "started":
            assert answer.get("started") is True, answer
        elif wanted == "waiting":
            assert answer.get("started") is True and "waits" in answer, answer
        elif wanted == "kept":
            assert answer["item"]["check_at"] == to_the_minute(at(9, 30).timestamp()), answer
        else:
            assert wanted in str(answer.get("error", "")), (wanted, answer)
    if case.then is not None and case.then[1] == "off":
        until(lambda: not any(t["status"] == "running" for t in rpc.call("task.list")["tasks"]))
        engine_passes(fake_openai)
        statuses = [_status_of(rpc, task) for task in held]
        assert statuses == ["ready"] * len(held), statuses
        text = paths.config_file().read_text()
        paths.config_file().write_text(text.replace("proactivity:\n  enabled: false\n", ""))
    until(lambda: nothing_running(rpc) and len(wake_up_runs()) >= case.wake_ups)
    assert quiet_for(0.5, lambda: len(wake_up_runs()) > case.wake_ups), wake_up_runs()
    for label, words in case.told.items():
        opening = next(body for body in fake_openai.requests if for_item(ids[label])(body))
        for said in words:
            assert said in first_message(opening), (said, first_message(opening)[:2000])
    needs = [
        c["open_item"]["id"] if c["open_item"] else None
        for c in rpc.call("execution.list")["cards"]
        if c["needs_you"]
    ]
    shown = [
        c["open_item"]["id"] if c["open_item"] else None
        for c in rpc.call("execution.list")["cards"]
    ]
    for label in case.cards:
        assert ids[label] in shown, (label, shown, needs, answers(fake_openai, is_wake_up))
    if case.next_round:
        until(rounds_ended)
        fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Nothing new."}), when=is_round)
        clock.now = at(11)
        opening = until(lambda: openings(fake_openai)[before_rounds + 1 :])[0]
        started = next(p for p in opening.split("\n\n") if p.startswith("Wake-ups the rounds"))
        for label, words in case.next_round.items():
            line = next(each for each in started.splitlines() if ids[label] in each)
            for said in words:
                assert said in line, (said, line)


@dataclass(frozen=True)
class WhenCase:
    id: str
    zone: str | None
    moved_to: datetime
    rounds: int
    config: str = ""
    standing_check: bool = True
    then: datetime | None = None
    then_rounds: int = 0
    last_says: tuple[str, ...] = ()
    last_not: tuple[str, ...] = ()


def when_cases() -> list[WhenCase]:
    cases = [
        WhenCase(f"utc-{hour:02d}h", "UTC", at(hour, 5), 1)
        for hour in (0, 4, 7, 8, 9, 12, 15, 19, 20, 21, 23)
    ]
    cases += [
        WhenCase("new-york-08h-is-12h-utc", "America/New_York", at(12, 5), 1),
        WhenCase(
            "new-york-07h-restricted-to-8-20",
            "America/New_York",
            at(11, 5),
            0,
            config="proactivity:\n  rounds:\n    day_start_hour: 8\n    day_end_hour: 20\n",
        ),
        WhenCase(
            "new-york-20h-restricted-to-8-20",
            "America/New_York",
            at(0, 5, day=10),
            0,
            config="proactivity:\n  rounds:\n    day_start_hour: 8\n    day_end_hour: 20\n",
        ),
        WhenCase("tokyo-09h-is-00h-utc", "Asia/Tokyo", at(0, 5, day=10), 1),
        WhenCase("tokyo-21h-is-12h-utc-runs-by-default", "Asia/Tokyo", at(12, 5), 1),
        WhenCase("kolkata-08h30-is-03h-utc", "Asia/Kolkata", at(3, 0), 1),
        WhenCase("no-time-zone-no-round", None, at(9, 5), 0),
        WhenCase(
            "proactivity-off-no-round",
            "UTC",
            at(9, 5),
            0,
            config="proactivity:\n  enabled: false\n",
        ),
        WhenCase("nothing-to-go-over-no-model-call", "UTC", at(9, 5), 0, standing_check=False),
        WhenCase(
            "a-later-day-start",
            "UTC",
            at(9, 5),
            0,
            config="proactivity:\n  rounds:\n    day_start_hour: 10\n",
        ),
        WhenCase(
            "a-later-day-end",
            "UTC",
            at(21, 5),
            1,
            config="proactivity:\n  rounds:\n    day_end_hour: 22\n",
        ),
        WhenCase("hourly-two-hours-two-rounds", "UTC", at(9, 5), 1, then=at(10, 5), then_rounds=2),
        WhenCase("hourly-same-hour-one-round", "UTC", at(9, 5), 1, then=at(9, 55), then_rounds=1),
        WhenCase(
            "every-30-minutes-two-in-an-hour",
            "UTC",
            at(9, 5),
            1,
            config="proactivity:\n  rounds:\n    every_minutes: 30\n",
            then=at(9, 35),
            then_rounds=2,
        ),
        WhenCase(
            "the-days-last-round-closes-the-day",
            "UTC",
            at(22, 5),
            1,
            then=at(23, 5),
            then_rounds=2,
            last_says=("closes the day", "future check"),
        ),
        WhenCase(
            "a-middle-round-does-not-close-the-day",
            "UTC",
            at(12, 5),
            1,
            then=at(13, 5),
            then_rounds=2,
            last_not=("closes the day",),
        ),
        WhenCase(
            "the-first-round-says-so",
            "UTC",
            at(9, 5),
            1,
            then=at(10, 5),
            then_rounds=2,
            last_not=("This is the first round",),
        ),
        WhenCase(
            "an-earlier-day-end",
            "UTC",
            at(17, 5),
            0,
            config="proactivity:\n  rounds:\n    day_end_hour: 17\n",
        ),
    ]
    return cases


def run_when_case(case: WhenCase, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock) -> None:
    """One row of when a round comes: the clock moved, and the rounds it brings."""
    if case.config:
        settings(case.config)
    if case.standing_check:
        heartbeat_file.add("Watch for any charge over $100")
    fake_openai.reply("Nothing needs the user.", when=is_round)
    clock.now = case.moved_to
    if case.zone:
        config.save_rep_timezone(case.zone)

    if case.rounds:
        until(lambda: openings(fake_openai))
    assert quiet_for(1.0, lambda: len(openings(fake_openai)) > case.rounds)
    assert len(openings(fake_openai)) == case.rounds
    if not case.rounds:
        assert fake_openai.requests == []
    if case.rounds == 1 and case.then is None:
        assert "This is the first round" in openings(fake_openai)[0]
    if case.then is None:
        return
    until(rounds_ended)
    fake_openai.reply("Nothing needs the user.", when=is_round)
    clock.now = case.then
    if case.then_rounds > case.rounds:
        until(lambda: len(openings(fake_openai)) >= case.then_rounds)
    assert quiet_for(1.0, lambda: len(openings(fake_openai)) > case.then_rounds)
    assert len(openings(fake_openai)) == case.then_rounds
    last = openings(fake_openai)[-1]
    for words in case.last_says:
        assert words in last, words
    for words in case.last_not:
        assert words not in last, words
