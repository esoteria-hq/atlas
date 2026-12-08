"""An Open item's Next check is its one timer
(docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md)."""

import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas import config, paths
from atlas.harness import task_authority
from atlas.store import card_dismissals, execution_cards, open_items, runs, tasks, wake_up_ends
from atlas.store.db import connect
from tests.api.atlas_card_results import RESULT
from tests.api.open_item_steps import into_an_ask_box, perform
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.holds import Hold
from tests.fakes.side_calls import is_coordinator_call
from tests.trace_command_cases import atlas
from tests.waits import HANG_GUARD, quiet_for, until

CHECK = "This run follows up Open item"


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, 9, hour, minute, tzinfo=UTC)


def is_check(body: dict[str, Any]) -> bool:
    return CHECK in str(conversation(body)[0]["content"])


def wait_until(holds: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not holds():
        assert time.monotonic() < deadline, "the engine never got there"
        time.sleep(0.02)


def tracked(fake: FakeOpenAI, rpc: Rpc, goal: str, check_at: float) -> str:
    session = rpc.call("session.create")["session_id"]
    item = _asked_in(fake, rpc, session, goal, check_at)
    into_an_ask_box(session)
    return item


def _asked_in(fake: FakeOpenAI, rpc: Rpc, session: str, goal: str, check_at: float) -> str:
    added = {
        "action": "add",
        "goal_key": goal,
        "text": f"Pricing sent to {goal}; their PO is owed.",
        "done_when": f"{goal}'s PO has arrived.",
        "next": "Chase the PO.",
        "waiting_on": "them",
        "check_at": check_at,
        "check_reason": "the PO was promised by today",
        "evidence": "The user asked to track the PO.",
    }
    return str(perform(fake, rpc, session, added)["item"]["id"])


def check_rows(item: str) -> list[tuple[str, str]]:
    with closing(connect()) as database:
        return database.execute(
            "SELECT version,stage FROM proactive_observations WHERE source='atlas.check' "
            "AND json_extract(context_json,'$.item')=?",
            (item,),
        ).fetchall()


def check_cards(item: str) -> list[execution_cards.Card]:
    with closing(connect()) as database:
        return [
            card
            for (task_id,) in database.execute(
                "SELECT task_id FROM execution_cards WHERE origin_kind='check' AND open_item_id=?",
                (item,),
            )
            if (card := execution_cards.find(database, task_id)) is not None
        ]


def test_a_due_next_check_starts_one_wake_up_whose_card_goes_straight_to_the_user(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    item = tracked(fake_openai, rpc, "acme", at(9).timestamp())
    card = {**RESULT, "title": "Acme's PO is two days late"}
    fake_openai.reply(ToolCall("PublishResultCard", card), when=is_check)
    fake_openai.reply("Shown the user Acme's late PO.", when=is_check)

    clock.now = at(9, 5)
    wait_until(
        lambda: any(c["title"] == card["title"] for c in rpc.call("execution.list")["cards"])
    )

    [shown] = [c for c in rpc.call("execution.list")["cards"] if c["title"] == card["title"]]
    assert shown["open_item_id"] == item
    [check] = check_cards(item)
    assert check.routine_id is None
    with closing(connect()) as database:
        task = tasks.find(database, check.task_id)
        assert task is not None and (task.toolset, task.trigger) == ("wake_up", "event")
        assert database.execute("SELECT count(*) FROM open_item_checks").fetchone() == (0,)
        assert database.execute("SELECT count(*) FROM coordinator_reports").fetchone() == (0,)
    opening = str(conversation(next(b for b in fake_openai.requests if is_check(b)))[0]["content"])
    assert "Not a message from the user" in opening.split("\n")[0]
    for said in [item, "the PO was promised by today", "act on whose move it is"]:
        assert said in opening
    assert not any(is_coordinator_call(each) for each in fake_openai.side_requests)
    assert quiet_for(0.75, lambda: len(check_rows(item)) > 1)
    assert [stage for _, stage in check_rows(item)] == ["admitted"]


def test_a_check_finishing_the_users_request_keeps_its_authority(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    item = tracked(fake_openai, rpc, "acme", at(9).timestamp())
    fake_openai.reply("Nothing changed.", when=is_check)

    clock.now = at(9, 5)
    wait_until(lambda: bool(check_cards(item)))

    [check] = check_cards(item)
    with closing(connect()) as database:
        task = tasks.find(database, check.task_id)
        assert task is not None
        authority = task_authority.of(database, task)
        assert authority.origin == "task_continuation"
        assert any(
            "Track this outcome" in direction.text for direction in authority.user_directions
        )
        assert not execution_cards.atlas_initiated(database, check.task_id)


def test_a_quiet_check_leaves_the_item_waiting_for_news(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    item = tracked(fake_openai, rpc, "acme", at(9).timestamp())
    fake_openai.reply("Nothing changed.", when=is_check)

    clock.now = at(9, 5)
    wait_until(lambda: bool(check_cards(item)) and _status(check_cards(item)[0]) == "completed")

    found = _item(item)
    assert found.check_at is None and found.monitoring == "active"
    assert quiet_for(0.75, lambda: len(check_rows(item)) > 1)


def test_a_check_that_fails_tries_again_later_backing_off(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    item = tracked(fake_openai, rpc, "acme", at(9).timestamp())
    fake_openai.fail(400, "invalid_request_error")

    clock.now = at(9, 5)
    wait_until(lambda: bool(check_cards(item)) and _status(check_cards(item)[-1]) == "failed")
    assert _item(item).check_at == at(9, 20).timestamp()
    fake_openai.fail(400, "invalid_request_error")
    clock.now = at(9, 21)
    wait_until(lambda: len(check_cards(item)) == 2 and _status(check_cards(item)[-1]) == "failed")
    assert _item(item).check_at == at(9, 51).timestamp()
    assert _item(item).monitoring == "active"


def test_a_check_that_fails_and_tries_again_shows_the_user_nothing(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    item = tracked(fake_openai, rpc, "acme", at(9).timestamp())
    fake_openai.fail(400, "invalid_request_error")

    clock.now = at(9, 5)
    wait_until(lambda: bool(check_cards(item)) and _status(check_cards(item)[-1]) == "failed")
    assert _item(item).check_at == at(9, 20).timestamp()
    assert _shown_on(rpc, item) == []
    fake_openai.reply("Nothing changed.", when=is_check)
    clock.now = at(9, 21)
    wait_until(
        lambda: len(check_cards(item)) == 2 and _status(check_cards(item)[-1]) == "completed"
    )
    assert _shown_on(rpc, item) == []
    assert _item(item).check_at is None


def test_a_check_that_keeps_failing_tells_the_user_once(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    item = tracked(fake_openai, rpc, "acme", at(9).timestamp())

    def fails(now: datetime, checks: int) -> None:
        fake_openai.fail(400, "invalid_request_error")
        clock.now = now
        wait_until(
            lambda: len(check_cards(item)) == checks and _status(check_cards(item)[-1]) == "failed"
        )

    fails(at(9, 5), 1)
    assert _shown_on(rpc, item) == []
    fails(at(9, 21), 2)
    [stuck] = _shown_on(rpc, item)
    assert stuck["stuck_fix"] == "try_again"
    assert stuck["stuck_need"] == (
        "Atlas couldn't check on “Pricing sent to acme; their PO is owed” twice in a row: "
        "Atlas's model couldn't take this request."
    )
    fails(at(9, 52), 3)
    assert [c["id"] for c in _shown_on(rpc, item)] == [stuck["id"]]
    assert _item(item).check_at == at(10, 52).timestamp()
    fake_openai.reply("Nothing changed.", when=is_check)
    clock.now = at(10)
    assert rpc.call("task.continue", {"task_id": stuck["id"]}) == {"accepted": True}
    assert _item(item).check_at == at(10).timestamp()
    wait_until(
        lambda: len(check_cards(item)) == 4 and _status(check_cards(item)[-1]) == "completed"
    )
    assert _shown_on(rpc, item) == []


def test_a_check_whose_run_lost_its_lease_runs_again_and_ends_once(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    item = tracked(fake_openai, rpc, "acme", at(9).timestamp())
    stall = Hold()
    fake_openai.reply(stall, ToolCall("SearchPastChats", {"query": "Acme PO"}), when=is_check)
    fake_openai.reply("Nothing changed.", when=is_check)

    clock.now = at(9, 5)
    stall.wait_reached()
    clock.now = at(9, 7)
    stall.release()
    wait_until(lambda: _status(check_cards(item)[-1]) not in {"running", "ready"})

    [check] = check_cards(item)
    assert _status(check) == "completed"
    assert _item(item).check_at is None
    assert [stage for _, stage in check_rows(item)] == ["admitted"]
    with closing(connect()) as database:
        [(row,)] = database.execute(
            "SELECT id FROM proactive_observations WHERE source='atlas.check'"
        ).fetchall()
        [end] = wake_up_ends.of(database, [row], now=clock().timestamp()).values()
    assert (end.ending, end.how, end.task_id) == ("done", "nothing", check.task_id)
    assert _shown_on(rpc, item) == []


def _shown_on(rpc: Rpc, item: str) -> list[dict[str, Any]]:
    return [c for c in rpc.call("execution.list")["cards"] if c["open_item_id"] == item]


def test_a_due_check_waits_while_proactivity_is_off_and_starts_once_it_is_on(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    item = tracked(fake_openai, rpc, "acme", at(9).timestamp())
    settings = paths.config_file().read_text() if paths.config_file().exists() else ""
    paths.config_file().write_text(settings + "proactivity:\n  enabled: false\n")
    fake_openai.reply("Nothing changed.", when=is_check)

    clock.now = at(9, 5)
    wait_until(lambda: bool(check_rows(item)))

    assert quiet_for(0.75, lambda: any(is_check(b) for b in fake_openai.requests))
    assert _item(item).check_at == at(9).timestamp()
    paths.config_file().write_text(settings)
    wait_until(lambda: any(is_check(b) for b in fake_openai.requests))


def test_stop_on_a_checks_card_pauses_its_item_and_resume_looks_again_now(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    item = tracked(fake_openai, rpc, "acme", at(9).timestamp())
    question = {"questions": [{"question": "Which Acme contact?", "options": ["Dana", "Lee"]}]}
    fake_openai.reply(ToolCall("AskUserQuestion", question), when=is_check)

    clock.now = at(9, 5)
    wait_until(lambda: bool(check_cards(item)) and _status(check_cards(item)[0]) == "waiting")
    [check] = check_cards(item)
    assert rpc.call("task.stop", {"task_id": check.task_id})["accepted"]

    paused = _item(item)
    assert (paused.monitoring, paused.check_at) == ("paused", None)
    fake_openai.reply("Looked again.", when=is_check)
    clock.now = at(9, 30)
    rpc.call("execution.attention", {"task_id": check.task_id, "action": "resume_tracking"})
    assert _item(item).check_at == at(9, 30).timestamp()
    wait_until(lambda: len(check_cards(item)) == 2)


def test_proactive_trace_distinguishes_stopped_withdrawn_and_waiting_checks(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, isolated_home: Path
) -> None:
    config.save_rep_timezone("UTC")
    stopped_item = tracked(fake_openai, rpc, "acme", at(9).timestamp())
    expiring_item = tracked(fake_openai, rpc, "globex", at(9).timestamp())
    question = {"questions": [{"question": "Chase the PO now?", "options": ["Now", "Later"]}]}
    for _ in range(2):
        fake_openai.reply(ToolCall("AskUserQuestion", question), when=is_check)
    clock.now = at(9, 5)

    def asked(item: str) -> tuple[execution_cards.Card, runs.Run] | None:
        cards = check_cards(item)
        if not cards or _status(cards[0]) != "waiting":
            return None
        [card] = cards
        with closing(connect()) as database:
            [run] = runs.of_task(database, card.task_id)
        return (card, run) if run.ended_at is not None and run.outcome is not None else None

    stopped, stopped_run = until(lambda: asked(stopped_item))
    expiring, expiring_run = until(lambda: asked(expiring_item))
    assert rpc.call("task.stop", {"task_id": stopped.task_id})["accepted"]
    args = ("trace", "proactive", "--source", "check", "--since", at(0).isoformat())

    def historical_answer_wait(run: runs.Run) -> str:
        header = atlas(isolated_home, "trace", "show", run.id).splitlines()[0]
        assert f"  {run.id}  " in header
        assert "  still waiting: answer, since " in header
        return header

    still_waiting = atlas(isolated_home, *args)
    live_history = historical_answer_wait(expiring_run)
    clock.now = datetime(2026, 10, 10, 8, tzinfo=UTC)

    def withdrawn() -> bool:
        with closing(connect()) as database:
            dismissal = card_dismissals.find(database, expiring.task_id)
            return dismissal is not None and dismissal.withdrawn_reason is not None

    until(withdrawn)
    after_expiry = atlas(isolated_home, *args)
    assert (
        f"kept: open-item:{stopped_item}  dropped: stopped (run {stopped_run.id})\n" in after_expiry
    )
    assert (
        f"kept: open-item:{expiring_item}  dropped: withdrawn (run {expiring_run.id})\n"
        in after_expiry
    )
    assert (
        f"kept: open-item:{expiring_item}  waiting: answer (run {expiring_run.id})\n"
        in still_waiting
    )
    historical_answer_wait(stopped_run)
    assert historical_answer_wait(expiring_run) == live_history


def _item(identifier: str) -> open_items.Item:
    with closing(connect()) as database:
        found = open_items.get(database, identifier)
    assert found is not None
    return found


def _status(card: execution_cards.Card) -> str:
    with closing(connect()) as database:
        task = tasks.find(database, card.task_id)
    assert task is not None
    return task.status
