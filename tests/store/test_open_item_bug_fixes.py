"""Regression tests for open-items store bugs found in live traces and code audit."""

from contextlib import closing
from typing import Any

from atlas.store import (
    next_checks,
    open_item_health,
    open_item_sources,
    open_items,
    open_items_file,
    runs,
)
from atlas.store.db import connect
from atlas.store.usage import Usage
from tests.store.work_origins import NOW, asked

FUTURE = NOW + 86_400.0
PAST = NOW - 3_600.0


def _seed(
    database: Any,
    goal_key: str,
    text: str,
    *,
    check_at: float | None = FUTURE,
    check_reason: str = "follow up",
    deadline: float | None = None,
    source_refs: list[dict[str, str]] | None = None,
    task_id: str = "",
    now: float = NOW,
) -> open_items.Item:
    return open_items.add(
        database,
        {
            "goal_key": goal_key,
            "text": text,
            "done_when": "Confirmed complete.",
            "next": "",
            "waiting_on": "them",
            "check_at": check_at,
            "check_reason": check_reason,
            "deadline": deadline,
            "source_refs": source_refs or [],
        },
        evidence="Seeded.",
        task_id=task_id,
        now=now,
    )


def test_rearm_preserves_explicit_none_check_reason_and_revision() -> None:
    with closing(connect()) as database:
        check = asked(database, "Check on Rohan")
        item = _seed(
            database,
            "rohan-ref",
            "Rohan reference ask",
            check_at=NOW,
            check_reason="initial check",
            task_id="",
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,title,scheduled_at,origin_kind,open_item_id) "
            "VALUES(?,'Check',?,'check',?)",
            (check.id, NOW, item.id),
        )
        updated = open_items.change(
            database,
            item.id,
            item.revision,
            {"check_at": None, "check_reason": "waiting for Rohan's reply"},
            evidence="Nothing new in mail; wait for his reply.",
            task_id=check.id,
            now=NOW + 10,
        )

        next_checks.completed(database, check.id, NOW + 15)

        after = open_items.get(database, item.id)
        assert after is not None
        assert after.revision == updated.revision
        assert after.check_at is None
        assert after.check_reason == "waiting for Rohan's reply"


def test_event_sourced_item_waiting_for_news_is_not_an_orphan() -> None:
    with closing(connect()) as database:
        mail_ref = {"source": "mail.thread", "connection_id": "gmail-1", "resource": "thread-1"}
        waiting = _seed(
            database,
            "rohan-mail",
            "Wait on Rohan's reply",
            check_at=None,
            check_reason="waiting for Rohan's reply",
            source_refs=[mail_ref],
            now=NOW - 100_000,
        )
        no_event = _seed(
            database,
            "file-only",
            "Check Airbnb shortlist",
            check_at=None,
            check_reason="the last check left no reason to look again",
            source_refs=[{"source": "file", "connection_id": "atlas", "resource": "saved/a.txt"}],
            now=NOW - 100_000,
        )

        assert [i.id for i in open_item_health.find_orphans(database, NOW)] == [no_event.id]
        healed = open_item_health.heal_orphans(database, NOW)
        assert healed == [no_event.id]
        refreshed_waiting = open_items.get(database, waiting.id)
        refreshed_healed = open_items.get(database, no_event.id)
        assert refreshed_waiting is not None and refreshed_waiting.check_at is None
        assert refreshed_healed is not None and refreshed_healed.check_at is not None
        assert refreshed_healed.check_reason == "automatic follow-up for active open item"
        last_writer = database.execute(
            "SELECT task_id FROM open_item_history WHERE item_id=? ORDER BY revision DESC LIMIT 1",
            (no_event.id,),
        ).fetchone()
        assert last_writer is not None and last_writer[0] == ""


def test_orphan_clear_blocks_unsourced_items_but_allows_event_sourced_items() -> None:
    with closing(connect()) as database:
        unsourced = _seed(database, "airbnb", "Book Airbnb", check_at=FUTURE)
        mail_ref = {"source": "mail.thread", "connection_id": "gmail-1", "resource": "thread-2"}
        sourced = _seed(
            database, "mail-item", "Wait on reply", check_at=FUTURE, source_refs=[mail_ref]
        )

        assert (
            open_item_health.orphan_clear_problem(
                database,
                unsourced,
                {**open_items.view(unsourced), "check_at": None},
                now=NOW,
            )
            is not None
        )
        assert (
            open_item_health.orphan_clear_problem(
                database,
                sourced,
                {**open_items.view(sourced), "check_at": None},
                now=NOW,
            )
            is None
        )


def test_heal_orphans_respects_check_ends_at_and_deadline() -> None:
    with closing(connect()) as database:
        expired_horizon = _seed(
            database, "expired-horizon", "Expired horizon item", check_at=None, now=NOW - 100_000
        )
        database.execute(
            "UPDATE open_items SET check_ends_at=? WHERE id=?", (NOW - 60, expired_horizon.id)
        )
        soon_deadline = _seed(
            database,
            "soon-dl",
            "Soon deadline item",
            check_at=None,
            deadline=NOW + 7200,
            now=NOW - 100_000,
        )

        healed = open_item_health.heal_orphans(database, NOW)
        assert expired_horizon.id not in healed
        assert soon_deadline.id in healed
        refreshed = open_items.get(database, soon_deadline.id)
        assert refreshed is not None and refreshed.check_at is not None
        assert NOW < refreshed.check_at < NOW + 7200


def test_of_change_excludes_round_and_connection_ready() -> None:
    assert open_item_sources.of_change("atlas.round", "conn-1", "res-1", "v1", {}) == []
    assert open_item_sources.of_change("connection.ready", "conn-1", "conn-1", "v1", {}) == []


def test_email_alias_source_routes_through_source_ids_for_verification() -> None:
    block = (
        "## Rohan ask\n"
        "- Done when: Rohan replies\n"
        "- Deadline: none\n"
        "- Opened: 2026-12-07\n"
        "- People: Rohan\n"
        "- Whose move: them\n"
        "- Tracking: active\n"
        "- Next check: none (waiting for reply)\n"
        "- Sources: email · 1a1a7d63fecc7969\n"
    )
    parsed = open_items_file.parse(block, now=NOW)
    assert parsed.values["source_refs"] == []
    assert parsed.values["source_ids"] == ["1a1a7d63fecc7969"]


def test_made_meanwhile_ignores_changes_while_task_sat_queued_before_running() -> None:
    with closing(connect()) as database:
        queued = asked(database, "Queued wake-up", now=NOW - 3600)
        _seed(database, "other-item", "Other item changed while queued", now=NOW - 1800)
        run = runs.begin(
            database,
            session_id=queued.session_id,
            task_id=queued.id,
            trigger="event",
            toolset="wake_up",
            surface="wake",
            prompt_version=None,
            model="test",
            now=NOW,
        )
        runs.end(database, run.id, ending="answered", detail=None, usage=Usage(), now=NOW + 1)

        added = open_items.add(
            database,
            {
                "goal_key": "queued-new-item",
                "text": "Atlassian admin migration",
                "done_when": "Admins verified.",
                "waiting_on": "user",
                "check_at": FUTURE,
            },
            evidence="Email arrived.",
            task_id=queued.id,
            now=NOW + 2,
            atlas_started=True,
        )
        assert added.text == "Atlassian admin migration"


def test_check_completion_and_failure_record_attempts_and_clear_stale_overdue() -> None:
    with closing(connect()) as database:
        item = _seed(database, "stuck-watch", "Watch vendor", check_at=FUTURE, deadline=PAST)
        open_item_health.mark_escalations(database, NOW)
        assert "overdue" in open_item_health.attention_line(
            database, item.id, deadline=PAST, now=NOW, fmt_when=lambda t: str(int(t))
        )

        # Extend deadline into the future: stale overdue escalation must clear.
        open_items.change(
            database,
            item.id,
            item.revision,
            {"deadline": FUTURE},
            evidence="Extended deadline.",
            task_id="",
            now=NOW + 10,
        )
        open_item_health.mark_escalations(database, NOW + 10)
        assert (
            open_item_health.attention_line(
                database, item.id, deadline=FUTURE, now=NOW + 10, fmt_when=lambda t: str(int(t))
            )
            == ""
        )

        # Three checks finishing with no progress should auto-increment checks_without_progress.
        for idx in range(open_item_health.STUCK_CHECK_THRESHOLD):
            chk = asked(database, f"Check {idx}", now=NOW + 20 + idx)
            database.execute(
                "INSERT INTO execution_cards(task_id,title,scheduled_at,origin_kind,open_item_id) "
                "VALUES(?,'Watch',?,'check',?)",
                (chk.id, NOW + 20 + idx, item.id),
            )
            next_checks.completed(database, chk.id, NOW + 25 + idx)

        health = open_item_health.health_of(database, item.id)
        assert health is not None
        assert health.checks_without_progress == open_item_health.STUCK_CHECK_THRESHOLD
        assert health.escalated_at is not None
        assert len(open_item_health.attempts_of(database, item.id)) == 3


def test_failed_check_attempts_do_not_count_as_no_progress_stuck_checks() -> None:
    from atlas.store import open_item_stuck

    with closing(connect()) as database:
        item = _seed(database, "infra-flaky", "Watch nightly workflow", check_at=FUTURE)
        for idx in range(open_item_health.STUCK_CHECK_THRESHOLD + 2):
            chk = asked(database, f"Failed check {idx}", now=NOW + 10 + idx)
            database.execute(
                "INSERT INTO execution_cards(task_id,title,scheduled_at,origin_kind,open_item_id) "
                "VALUES(?,'Watch',?,'check',?)",
                (chk.id, NOW + 10 + idx, item.id),
            )
            next_checks.failed(database, chk.id, NOW + 15 + idx)

        health = open_item_health.health_of(database, item.id)
        assert health is not None
        assert health.checks_without_progress == 0
        assert health.escalated_at is None
        assert len(open_item_health.attempts_of(database, item.id, limit=10)) == 5
        assert open_item_stuck.surface_stuck(database, NOW + 100) == []


def test_completed_round_breaks_consecutive_check_failure_streak_and_releases_stuck_card() -> None:
    from atlas.store import observations, round_wake_ups, stuck_cards

    with closing(connect()) as database:
        item = _seed(database, "round-breaks-streak", "Restore nightly UI", check_at=NOW + 10)

        first = asked(database, "Check 1", now=NOW + 10)
        database.execute("UPDATE tasks SET status='failed' WHERE id=?", (first.id,))
        obs1 = observations.receive(database, next_checks.observation(item, NOW + 10), NOW + 10)
        observations.admit(database, obs1.id, first.id)
        next_checks.failed(database, first.id, NOW + 12)

        round_task = asked(database, "Round check", now=NOW + 100)
        database.execute("UPDATE tasks SET status='completed' WHERE id=?", (round_task.id,))
        round_obs = observations.receive(
            database,
            round_wake_ups.observation(
                item, "Follow up", [], round_wake_ups.Starter("r1", "round"), NOW + 100
            ),
            NOW + 100,
        )
        observations.admit(database, round_obs.id, round_task.id)

        stuck_cards.raise_card(
            database,
            key=next_checks.STUCK + item.id,
            title="A check that keeps failing",
            reason="Atlas couldn't check on this item twice in a row.",
            now=NOW + 105,
            open_item_id=item.id,
        )
        next_checks.completed(database, round_task.id, NOW + 110)
        assert stuck_cards.raised(database, next_checks.STUCK + item.id) is None

        second = asked(database, "Check 2", now=NOW + 200)
        database.execute("UPDATE tasks SET status='failed' WHERE id=?", (second.id,))
        item_reloaded = open_items.get(database, item.id)
        assert item_reloaded is not None and item_reloaded.check_at is not None
        obs2 = observations.receive(
            database, next_checks.observation(item_reloaded, NOW + 200), NOW + 200
        )
        observations.admit(database, obs2.id, second.id)
        next_checks.failed(database, second.id, NOW + 202)
        next_checks.failed_again(
            database, second.id, "Codex stopped before it finished.", NOW + 202
        )
        assert stuck_cards.raised(database, next_checks.STUCK + item.id) is None


def test_repair_migration_canonicalizes_email_aliases_and_cleans_junk_sources() -> None:
    import json
    from pathlib import Path

    migration = Path(
        "atlas/store/migrations/202612122230_repair_open_item_sources_and_merges.sql"
    ).read_text(encoding="utf-8")
    with closing(connect()) as database:
        database.execute(
            "INSERT INTO connections(id,provider,address,account_key,connected_at) "
            "VALUES('conn-gmail-1','google','vivek@gmail.com','vivek@gmail.com',?)",
            (NOW,),
        )
        dirty = _seed(
            database,
            "dirty-sources",
            "Rohan ask",
            source_refs=[
                {"source": "email", "connection_id": "vivek@gmail.com", "resource": "th-1"},
                {"source": "mail.thread", "connection_id": "conn-gmail-1", "resource": "th-1"},
                {"source": "atlas.round", "connection_id": "conn-1", "resource": "r-1"},
                {"source": "connection.ready", "connection_id": "conn-1", "resource": "conn-1"},
                {"source": "rolodex", "connection_id": "atlas", "resource": "people/rohan.md"},
            ],
        )
        database.executescript(migration)
        cleaned = open_items.get(database, dirty.id)
        assert cleaned is not None
        refs = json.loads(cleaned.sources_json)
        assert refs == [
            {"source": "mail.thread", "connection_id": "conn-gmail-1", "resource": "th-1"},
            {"source": "rolodex", "connection_id": "atlas", "resource": "people/rohan.md"},
        ]


def test_merge_open_items_keeps_steps_when_target_has_step_id_gap() -> None:
    with closing(connect()) as database:
        target = _seed(database, "merge-target", "Primary vendor thread")
        source = _seed(database, "merge-source", "Duplicate vendor thread")
        open_item_health.replace_steps(
            database,
            target.id,
            [{"step_id": "step-2", "title": "Confirm pricing", "status": "open"}],
            now=NOW,
        )
        open_item_health.replace_steps(
            database,
            source.id,
            [{"step_id": "step-2", "title": "Collect signed W-9", "status": "open"}],
            now=NOW,
        )
        open_items.change(
            database,
            source.id,
            source.revision,
            {"inactive_reason": f"merged into {target.id}"},
            evidence="Duplicate of primary vendor thread.",
            task_id="",
            now=NOW + 10,
            resolution="dropped",
        )

        steps = open_item_health.steps_of(database, target.id)
        assert [step.title for step in steps] == ["Confirm pricing", "Collect signed W-9"]
        assert len({step.step_id for step in steps}) == 2


def test_replace_steps_assigns_unique_ids_when_fallback_collides_with_kept_step_id() -> None:
    with closing(connect()) as database:
        item = _seed(database, "steps-collision", "Checklist after deleting step-1")
        saved = open_item_health.replace_steps(
            database,
            item.id,
            [
                {"step_id": "step-2", "title": "Review redlines", "status": "done"},
                {"title": "Send final copy", "status": "open"},
                {"step_id": "step-2", "title": "Confirm receipt", "status": "open"},
                {"step_id": "x" * 81, "title": "Archive signed PDF", "status": "open"},
            ],
            now=NOW,
        )
        assert [step.title for step in saved] == [
            "Review redlines",
            "Send final copy",
            "Confirm receipt",
            "Archive signed PDF",
        ]
        assert len({step.step_id for step in saved}) == 4
