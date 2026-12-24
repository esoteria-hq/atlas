from contextlib import closing
from datetime import UTC, datetime
from typing import Any

from atlas import paths
from atlas.api.tidy_up import TidyUp
from atlas.config import language_model
from atlas.harness.agent import Agent
from atlas.store import (
    execution_cards,
    open_item_health,
    open_item_stuck,
    open_items,
    stuck_cards,
    stuck_needs,
)
from atlas.store.db import connect
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.store.work_origins import NOW, asked

FUTURE = NOW + 86_400.0
HOUR = 3600.0


def _seed(
    database: Any,
    goal_key: str,
    text: str,
    *,
    check_at: float | None = FUTURE,
    task_id: str = "",
    now: float = NOW,
) -> open_items.Item:
    return open_items.add(
        database,
        {
            "goal_key": goal_key,
            "text": text,
            "done_when": "Confirmed complete.",
            "next": "Follow up.",
            "waiting_on": "them",
            "check_at": check_at,
            "people": [],
            "source_refs": [],
        },
        evidence="Seeded from user request.",
        task_id=task_id,
        now=now,
    )


def _record_stalls(
    database: Any,
    item_id: str,
    count: int,
    *,
    outcome: str = "no_progress",
    summary: str = "Checked inbox with no reply",
    now: float = NOW,
) -> None:
    for idx in range(count):
        open_item_health.record_attempt(
            database,
            item_id,
            summary=summary,
            outcome=outcome,
            evidence="No new response.",
            task_id="",
            now=now + idx * 60.0,
        )


def test_surfaces_one_stuck_card_at_threshold_and_is_idempotent() -> None:
    with closing(connect()) as database:
        item = _seed(database, "acme-msa", "Collect signed Q4 MSA from Acme")
        _record_stalls(database, item.id, open_item_health.STUCK_CHECK_THRESHOLD - 1)

        assert open_item_stuck.surface_stuck(database, NOW + 200) == []
        assert stuck_cards.raised(database, open_item_stuck.STUCK_KEY + item.id) is None

        open_item_health.record_attempt(
            database,
            item.id,
            summary="Waiting on legal approval",
            outcome="blocked",
            evidence="Legal thread still open.",
            task_id="",
            now=NOW + 240,
        )

        raised = open_item_stuck.surface_stuck(database, NOW + 300)
        assert len(raised) == 1
        card_id = raised[0]
        assert stuck_cards.raised(database, open_item_stuck.STUCK_KEY + item.id) == card_id

        card = execution_cards.find(database, card_id)
        assert card is not None
        assert card.open_item_id == item.id
        assert card.origin_kind == "follow"
        assert card.origin_id == open_item_stuck.STUCK_KEY + item.id
        assert card.title == "An item stuck with no progress"
        assert bool(card.visible) is True

        stuck = stuck_cards.find(database, card_id)
        assert stuck is not None
        assert stuck.fix == "try_again"
        assert stuck_needs.refusal(stuck.reason, "try_again", None) is None
        assert len(stuck.reason) <= stuck_needs.MOST_CHARS
        assert "Collect signed Q4 MSA from Acme" in stuck.reason
        assert "Waiting on legal approval" in stuck.reason

        assert open_item_stuck.surface_stuck(database, NOW + 600) == []
        count = database.execute(
            "SELECT COUNT(*) FROM execution_cards WHERE origin_kind='follow' AND origin_id=?",
            (open_item_stuck.STUCK_KEY + item.id,),
        ).fetchone()[0]
        assert count == 1


def test_stuck_reason_falls_back_when_text_and_summary_exceed_limit() -> None:
    with closing(connect()) as database:
        long_text = "Confirm final enterprise renewal terms " + ("and signatures " * 12)
        long_summary = "Checked every thread and portal status " + ("without any update " * 10)
        item = _seed(database, "long-renewal", long_text)
        _record_stalls(
            database,
            item.id,
            open_item_health.STUCK_CHECK_THRESHOLD,
            summary=long_summary,
        )

        raised = open_item_stuck.surface_stuck(database, NOW + 300)
        assert len(raised) == 1
        stuck = stuck_cards.find(database, raised[0])
        assert stuck is not None
        assert stuck_needs.refusal(stuck.reason, "try_again", None) is None
        assert stuck.reason == "Atlas checked this item 3 times with no progress."


def test_skips_items_with_live_card_check_card_or_inactive_state() -> None:
    with closing(connect()) as database:
        with_live = _seed(database, "with-live", "Follow up on vendor quote")
        with_check_stuck = _seed(database, "with-check", "Monitor billing reply")
        paused = _seed(database, "paused-item", "Wait on Q3 board deck")
        stopped = _seed(database, "stopped-item", "Chase expired trial")
        closed = _seed(database, "closed-item", "Send finalized NDA")

        for item in (with_live, with_check_stuck, paused, stopped, closed):
            _record_stalls(database, item.id, open_item_health.STUCK_CHECK_THRESHOLD)

        live_task = asked(database, "Draft follow-up for vendor quote", now=NOW + 200)
        database.execute(
            "INSERT INTO execution_cards"
            "(task_id,routine_id,title,scheduled_at,origin_kind,origin_id,open_item_id,visible) "
            "VALUES(?,NULL,'Vendor quote update',?,'event','',?,1)",
            (live_task.id, NOW + 200, with_live.id),
        )
        execution_cards.surface(database, live_task.id, NOW + 200, urgent=True)

        stuck_cards.raise_card(
            database,
            key="check:" + with_check_stuck.id,
            title="A check that keeps failing",
            reason="Atlas couldn't check on this item twice in a row.",
            now=NOW + 200,
            open_item_id=with_check_stuck.id,
        )

        open_items.change(
            database,
            paused.id,
            paused.revision,
            {"monitoring": "paused", "inactive_reason": "User asked to pause."},
            evidence="Paused by user.",
            task_id="",
            now=NOW + 250,
        )
        open_items.change(
            database,
            stopped.id,
            stopped.revision,
            {"monitoring": "stopped", "inactive_reason": "No longer needed."},
            evidence="Stopped by user.",
            task_id="",
            now=NOW + 250,
        )
        open_items.change(
            database,
            closed.id,
            closed.revision,
            {},
            evidence="Signed NDA received.",
            task_id="",
            now=NOW + 250,
            resolution="fulfilled",
        )

        assert open_item_stuck.surface_stuck(database, NOW + 300) == []
        for item in (with_live, with_check_stuck, paused, stopped, closed):
            assert stuck_cards.raised(database, open_item_stuck.STUCK_KEY + item.id) is None


def test_respects_user_stop_until_progress_resets_it() -> None:
    with closing(connect()) as database:
        item = _seed(database, "stop-respect", "Wait on legal review")
        _record_stalls(database, item.id, open_item_health.STUCK_CHECK_THRESHOLD)

        first = open_item_stuck.surface_stuck(database, NOW + 300)
        assert len(first) == 1
        card_id = first[0]

        stuck_cards.stopped(database, [card_id], NOW + 350)
        assert stuck_cards.raised(database, open_item_stuck.STUCK_KEY + item.id) is None

        assert open_item_stuck.surface_stuck(database, NOW + 400) == []
        assert stuck_cards.raised(database, open_item_stuck.STUCK_KEY + item.id) is None

        _record_stalls(database, item.id, 1, now=NOW + 450)
        assert open_item_stuck.surface_stuck(database, NOW + 500) == []
        assert stuck_cards.raised(database, open_item_stuck.STUCK_KEY + item.id) is None

        open_item_health.record_attempt(
            database,
            item.id,
            summary="Legal sent redlines back",
            outcome="progressed",
            evidence="Email received from counsel.",
            task_id="",
            now=NOW + 600,
        )

        _record_stalls(database, item.id, open_item_health.STUCK_CHECK_THRESHOLD, now=NOW + 700)
        second = open_item_stuck.surface_stuck(database, NOW + 1000)
        assert len(second) == 1
        assert second[0] != card_id
        assert stuck_cards.raised(database, open_item_stuck.STUCK_KEY + item.id) == second[0]


def test_releases_stuck_card_on_progress_pause_close_or_missing_item() -> None:
    with closing(connect()) as database:
        progressed = _seed(database, "prog-item", "Collect vendor W-9")
        paused = _seed(database, "pause-release", "Follow up on renewal")
        closed = _seed(database, "close-release", "Confirm wire transfer")
        reset_health = _seed(database, "reset-release", "Check staging deploy")

        for item in (progressed, paused, closed, reset_health):
            _record_stalls(database, item.id, open_item_health.STUCK_CHECK_THRESHOLD)

        raised = open_item_stuck.surface_stuck(database, NOW + 300)
        assert len(raised) == 4

        missing_key = open_item_stuck.STUCK_KEY + "nonexistent-item"
        stuck_cards.raise_card(
            database,
            key=missing_key,
            title=open_item_stuck.STUCK_TITLE,
            reason="Atlas checked this item 3 times with no progress.",
            now=NOW + 300,
        )
        assert stuck_cards.raised(database, missing_key) is not None

        progressed_card_id = stuck_cards.raised(database, open_item_stuck.STUCK_KEY + progressed.id)
        assert progressed_card_id is not None
        open_item_health.record_attempt(
            database,
            progressed.id,
            summary="Vendor uploaded W-9 PDF",
            outcome="progressed",
            evidence="Attachment received.",
            task_id="",
            now=NOW + 400,
        )
        assert stuck_cards.raised(database, open_item_stuck.STUCK_KEY + progressed.id) is None
        progressed_card = execution_cards.find(database, progressed_card_id)
        assert progressed_card is not None and not progressed_card.visible

        open_items.change(
            database,
            paused.id,
            paused.revision,
            {"monitoring": "paused", "inactive_reason": "Paused until next week."},
            evidence="Paused.",
            task_id="",
            now=NOW + 450,
        )
        open_items.change(
            database,
            closed.id,
            closed.revision,
            {},
            evidence="Wire confirmed in bank statement.",
            task_id="",
            now=NOW + 450,
            resolution="fulfilled",
        )
        database.execute(
            "UPDATE open_item_watch_health SET checks_without_progress=1 WHERE item_id=?",
            (reset_health.id,),
        )

        assert open_item_stuck.surface_stuck(database, NOW + 500) == []
        for key in (
            open_item_stuck.STUCK_KEY + paused.id,
            open_item_stuck.STUCK_KEY + closed.id,
            open_item_stuck.STUCK_KEY + reset_health.id,
            missing_key,
        ):
            assert stuck_cards.raised(database, key) is None


def test_tidy_up_tick_surfaces_stuck_items_only_when_proactivity_enabled(
    fake_openai: FakeOpenAI,
) -> None:
    clock = MovableClock(datetime(2026, 11, 6, 9, 0, tzinfo=UTC))
    now = clock().timestamp()
    with closing(connect()) as database:
        item = _seed(database, "tidy-stuck", "Follow up on partner sign-off", now=now - 1000)
        _record_stalls(
            database,
            item.id,
            open_item_health.STUCK_CHECK_THRESHOLD,
            now=now - 500,
        )
        agent = Agent(
            database,
            fake_openai.client(),
            language_model=language_model(),
            profile="dana",
            clock=clock,
        )
        tidy = TidyUp(agent, database)

        paths.config_file().write_text("proactivity:\n  enabled: false\n")
        tidy.tick(now)
        assert stuck_cards.raised(database, open_item_stuck.STUCK_KEY + item.id) is None

        paths.config_file().write_text("proactivity:\n  enabled: true\n")
        tidy.tick(now + HOUR + 1)
        card_id = stuck_cards.raised(database, open_item_stuck.STUCK_KEY + item.id)
        assert card_id is not None
        card = execution_cards.find(database, card_id)
        assert card is not None and bool(card.visible) is True


def test_try_again_on_stuck_open_item_card_schedules_immediate_check_or_releases() -> None:
    from atlas.store import stuck_fixes

    with closing(connect()) as database:
        active = _seed(database, "retry-active", "Confirm contract countersignature")
        paused = _seed(database, "retry-paused", "Confirm paused quote")
        for item in (active, paused):
            _record_stalls(database, item.id, open_item_health.STUCK_CHECK_THRESHOLD)

        open_item_stuck.surface_stuck(database, NOW + 300)
        active_card = stuck_cards.raised(database, open_item_stuck.STUCK_KEY + active.id)
        paused_card = stuck_cards.raised(database, open_item_stuck.STUCK_KEY + paused.id)
        assert active_card is not None and paused_card is not None

        assert stuck_fixes.again(database, active_card, NOW + 400) is True
        reloaded = open_items.get(database, active.id)
        assert reloaded is not None and reloaded.check_at == NOW + 400

        open_items.change(
            database,
            paused.id,
            paused.revision,
            {"monitoring": "paused", "inactive_reason": "Paused by user.", "check_at": None},
            evidence="Paused before Try again.",
            task_id="",
            now=NOW + 410,
        )
        assert stuck_fixes.again(database, paused_card, NOW + 420) is True
        assert stuck_cards.raised(database, open_item_stuck.STUCK_KEY + paused.id) is None
