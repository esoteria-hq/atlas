"""Deterministic scenarios 4-6: revisions/voice, skills/overlays, and continual harness."""

from __future__ import annotations

import inspect
import json
import sqlite3
from pathlib import Path

from evals.self_improvement.common import DAY, NOW, CheckResult, fresh_profile, run_check


def _c_revise_persisted() -> CheckResult:
    _, conn = fresh_profile()
    try:
        tables = {
            str(r[0])
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        has_store = "draft_revisions" in tables or "attribution_events" in tables
        return CheckResult(
            "4_revisions_voice",
            "approval_revise_words_persisted",
            "deterministic",
            has_store,
            "Revision instruction table present"
            if has_store
            else "GAP: approval.revise discards params.words; no persistence table",
        )
    finally:
        conn.close()


def _c_slack_only_voice() -> CheckResult:
    from atlas.your_voice import learn as yv_learn

    src = Path(yv_learn.__file__).read_text(encoding="utf-8")
    mail_only = 'if not any(reach.allows("mail") for reach in reachable(self._using)):' in src
    return CheckResult(
        "4_revisions_voice",
        "your_voice_supports_slack_only_users",
        "deterministic",
        not mail_only,
        "YourVoice learns from Slack drafts without requiring a mail connection"
        if not mail_only
        else "BUG: YourVoice aborts whenever user has no mail connection",
    )


def run_scenario_4_revisions_and_voice() -> list[CheckResult]:
    return [
        run_check("4_revisions_voice", "approval_revise_words_persisted", _c_revise_persisted),
        run_check("4_revisions_voice", "your_voice_supports_slack_only_users", _c_slack_only_voice),
    ]


def _c_newest_moments() -> CheckResult:
    from atlas.api import skill_review as sr_api
    from atlas.store.skill_review import Moment, Request

    moments = tuple(Moment("user", f"old message {i}") for i in range(70)) + (
        Moment("user", "RECENT_CORRECTION_THIS_WEEK: add close dates column"),
    )
    req = Request("s1", NOW.timestamp(), "chat", moments, ("corrected",))
    rendered = sr_api._the_chat(  # pyright: ignore[reportPrivateUsage] - benchmark tests slice order
        req
    )
    ok = any("RECENT_CORRECTION_THIS_WEEK" in line for line in rendered)
    return CheckResult(
        "5_skills_overlays",
        "skill_review_keeps_newest_moments",
        "deterministic",
        ok,
        "Recent correction preserved in _the_chat"
        if ok
        else "BUG: _the_chat sliced moments[:60], dropping this week's correction",
    )


def _c_no_permanent_lockout() -> CheckResult:
    _, conn = fresh_profile()
    try:
        from atlas.store import sessions
        from atlas.store.skill_review import offered

        t_old = NOW.timestamp() - 21 * DAY
        sessions.create_session(conn, "s0", source="job", model="deepseek-flash", now=t_old)
        conn.execute(
            "INSERT INTO approvals (id, kind, status, summary, payload, created_at, "
            "decided_at, decided_by, session_id, tool_call_id, account, outcome) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "apr_skill_old",
                "skill.save",
                "sent",
                "Improved renewal report",
                json.dumps({"action": "update", "name": "renewal-report"}),
                t_old,
                t_old,
                "pressed",
                "s0",
                "tc0",
                "atlas",
                json.dumps({"undone_at": t_old + 60}),
            ),
        )
        conn.commit()
        sig = inspect.signature(offered)
        blocked = offered(conn, now=NOW.timestamp()) if "now" in sig.parameters else offered(conn)
        locked = ("update", "renewal-report") in blocked
        return CheckResult(
            "5_skills_overlays",
            "skill_review_no_permanent_undo_lockout",
            "deterministic",
            not locked,
            "Old undone skill update expires from lockout after cooldown"
            if not locked
            else "BUG: Undoing one update permanently bans future updates forever",
        )
    finally:
        conn.close()


def _c_card_press_failures() -> CheckResult:
    from atlas.store import skill_review as sr_store

    src = Path(sr_store.__file__).read_text(encoding="utf-8")
    joins = "card_press:" in src
    return CheckResult(
        "5_skills_overlays",
        "skill_review_tracks_card_press_failures",
        "deterministic",
        joins,
        "store.skill_review captures card_press:* tool failures"
        if joins
        else "BUG: card_press:* failures unjoined and stripped by _as_seen",
    )


def _c_subagent_skills() -> CheckResult:
    from atlas.store import skill_review as sr_store

    src = Path(sr_store.__file__).read_text(encoding="utf-8")
    reads = (
        "parent_id IS NOT NULL" in src
        or "subagent" in src.lower()
        or "child" in src.lower()
        or "tree" in src.lower()
    )
    return CheckResult(
        "5_skills_overlays",
        "skill_review_observes_subagent_skills",
        "deterministic",
        reads,
        "skill_review includes child subagent skill loads"
        if reads
        else "BUG: skill_review only queries t.parent_id IS NULL",
    )


def _c_overlays() -> CheckResult:
    from atlas.skills import catalog

    has_overlays = hasattr(catalog, "load_overlay") or hasattr(catalog, "overlay_path")
    return CheckResult(
        "5_skills_overlays",
        "bundled_skill_overlays_supported",
        "deterministic",
        has_overlays,
        "Bundled skill overlays supported at load time"
        if has_overlays
        else "GAP: No bundled skill overlay mechanism exists",
    )


def run_scenario_5_skills_and_overlays() -> list[CheckResult]:
    return [
        run_check("5_skills_overlays", "skill_review_keeps_newest_moments", _c_newest_moments),
        run_check(
            "5_skills_overlays", "skill_review_no_permanent_undo_lockout", _c_no_permanent_lockout
        ),
        run_check(
            "5_skills_overlays", "skill_review_tracks_card_press_failures", _c_card_press_failures
        ),
        run_check("5_skills_overlays", "skill_review_observes_subagent_skills", _c_subagent_skills),
        run_check("5_skills_overlays", "bundled_skill_overlays_supported", _c_overlays),
    ]


def _c_digest(conn: sqlite3.Connection) -> CheckResult:
    from atlas.memory import continual_harness as ch

    commit_res = ch.commit_refinement(
        conn,
        trigger="test_tool_failure",
        rationale="HubSpot deal stage requires pipeline B",
        expected_outcome="Eliminate HubSpot stage errors",
        edits=[
            ch.HarnessEdit(
                action="create",
                kind="harness_note",
                id="hubspot_pipeline_b",
                title="HubSpot pipeline B stages",
                content="When updating HubSpot deal stage Contract Sent, use pipeline B.",
                scope="candidate",
                target="tool:hubspot",
            )
        ],
        baseline_versions={},
        now=NOW.timestamp(),
    )
    digest, fp1 = ch.render_digest(
        query="update HubSpot deal stage Contract Sent", now=NOW.timestamp()
    )
    ok = commit_res.applied_count == 1 and "HubSpot pipeline B stages" in digest and bool(fp1)
    return CheckResult(
        "6_continual_harness",
        "unified_harness_notes_and_digest",
        "deterministic",
        ok,
        f"applied={commit_res.applied_count}, fp={fp1[:12]}",
    )


def _c_cas(conn: sqlite3.Connection) -> CheckResult:
    from atlas.memory import continual_harness as ch

    stale_res = ch.commit_refinement(
        conn,
        trigger="stale_plan",
        rationale="Stale concurrent edit",
        expected_outcome="Should reject",
        edits=[
            ch.HarnessEdit(
                action="update",
                kind="harness_note",
                id="hubspot_pipeline_b",
                title="Stale overwrite",
                content="Stale content",
            )
        ],
        baseline_versions={"harness_note:hubspot_pipeline_b": 0},
        now=NOW.timestamp() + 5,
    )
    ok = stale_res.applied_count == 0 and any(
        "changed" in (e.error or "").lower() or "conflict" in (e.error or "").lower()
        for e in stale_res.edits
    )
    errs = [e.error for e in stale_res.edits]
    return CheckResult(
        "6_continual_harness",
        "cas_conflict_rejection",
        "deterministic",
        ok,
        f"stale applied={stale_res.applied_count}, errors={errs}",
    )


def _c_rollback(conn: sqlite3.Connection) -> CheckResult:
    from atlas.memory import continual_harness as ch

    history = ch.list_refinements(conn, limit=5)
    target_id = next(h.id for h in history if h.applied_count > 0)
    rb = ch.rollback_refinement(conn, target_id, reason="test", now=NOW.timestamp() + 10)
    after_rb = ch.load_state()
    gone = "hubspot_pipeline_b" not in after_rb.entries["harness_note"]
    ok = rb.applied_count == 1 and gone
    return CheckResult(
        "6_continual_harness",
        "snapshot_rollback_exact",
        "deterministic",
        ok,
        f"rollback applied={rb.applied_count}, entry_gone={gone}",
    )


def _c_closed_loop(conn: sqlite3.Connection) -> CheckResult:
    from atlas.harness import refinement_evaluator as ev_mod
    from atlas.memory import continual_harness as ch

    ch.commit_refinement(
        conn,
        trigger="draft_edits",
        rationale="Shorten buyer emails",
        expected_outcome="Lower edit ratio",
        edits=[
            ch.HarnessEdit(
                action="create",
                kind="harness_note",
                id="short_buyer_emails",
                title="Short buyer emails",
                content="Keep buyer follow-ups under 3 sentences.",
                scope="candidate",
                target="draft:email",
            )
        ],
        baseline_versions={},
        baseline_metric=0.60,
        now=NOW.timestamp() + 20,
    )
    ch.commit_refinement(
        conn,
        trigger="noisy_signal",
        rationale="Add emojis to legal emails",
        expected_outcome="Higher engagement",
        edits=[
            ch.HarnessEdit(
                action="create",
                kind="harness_note",
                id="emoji_legal",
                title="Emoji legal",
                content="Add celebratory emojis to legal notices.",
                scope="candidate",
                target="draft:email",
            )
        ],
        baseline_versions={},
        baseline_metric=0.10,
        now=NOW.timestamp() + 21,
    )
    for i in range(5):
        ev_mod.record_invocation_outcome(
            conn,
            entry_key="harness_note:short_buyer_emails",
            edit_ratio=0.10,
            acted_on=True,
            failed=False,
            now=NOW.timestamp() + 100 + i,
        )
        ev_mod.record_invocation_outcome(
            conn,
            entry_key="harness_note:emoji_legal",
            edit_ratio=0.85,
            acted_on=False,
            failed=False,
            now=NOW.timestamp() + 100 + i,
        )
    summary = ev_mod.evaluate_pending(conn, now=NOW.timestamp() + 200)
    final = ch.load_state()
    good_entry = final.entries["harness_note"].get("short_buyer_emails")
    bad_entry = final.entries["harness_note"].get("emoji_legal")
    ok = (
        good_entry is not None
        and good_entry.scope == "global"
        and bad_entry is None
        and summary["promoted"] >= 1
        and summary["rolled_back"] >= 1
    )
    return CheckResult(
        "6_continual_harness",
        "closed_loop_promotion_and_auto_rollback",
        "deterministic",
        ok,
        f"summary={summary}, good_scope={good_entry.scope if good_entry else None}, "
        f"bad_removed={bad_entry is None}",
    )


def run_scenario_6_continual_harness() -> list[CheckResult]:
    _, conn = fresh_profile()
    try:
        return [
            run_check(
                "6_continual_harness", "unified_harness_notes_and_digest", lambda: _c_digest(conn)
            ),
            run_check("6_continual_harness", "cas_conflict_rejection", lambda: _c_cas(conn)),
            run_check("6_continual_harness", "snapshot_rollback_exact", lambda: _c_rollback(conn)),
            run_check(
                "6_continual_harness",
                "closed_loop_promotion_and_auto_rollback",
                lambda: _c_closed_loop(conn),
            ),
        ]
    finally:
        conn.close()
