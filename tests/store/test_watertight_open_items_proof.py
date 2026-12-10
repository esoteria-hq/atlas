"""Before-vs-After proof and unit tests for watertight open_items: evidence-grounded close gate,
orphan-active guard with stuck/overdue escalation, multi-step progress and attempts, and semantic
duplicate guard with paraphrased lookup."""

from contextlib import closing
from typing import Any, cast

import numpy as np
import pytest

from atlas.store import open_item_health, open_item_search, open_items, open_items_file
from atlas.store.db import connect
from tests.store.work_origins import NOW, asked

FUTURE = NOW + 86_400.0
PAST = NOW - 3_600.0


def _topic_embedder(texts: list[str], is_query: bool) -> np.ndarray[Any, Any]:
    """Deterministic unit-norm topic vectors for testing semantic similarity without network."""
    del is_query
    topics = (
        ("acme", "msa", "contract", "agreement", "signature", "signed", "legal", "redline"),
        ("hooli", "invoice", "billing", "bill", "payment", "paid", "overdue", "wire"),
        ("sasha", "pr", "pull", "review", "merge", "merged", "branch", "lint"),
        ("venue", "offsite", "hotel", "catering", "conference", "location", "space"),
        ("security", "soc2", "questionnaire", "audit", "compliance", "vendor", "infosec"),
    )
    rows: list[list[float]] = []
    for text in texts:
        low = text.lower()
        vec = [
            float(sum(1 for kw in group if kw in low)) + 0.01 * (idx + 1)
            for idx, group in enumerate(topics)
        ]
        arr = np.array(vec, dtype=np.float32)
        norm = float(np.linalg.norm(arr))
        rows.append((arr / max(norm, 1e-12)).tolist())
    return np.array(rows, dtype=np.float32)


def _seed(
    database: Any,
    goal_key: str,
    text: str,
    *,
    done_when: str = "Confirmed complete.",
    check_at: float | None = FUTURE,
    deadline: float | None = None,
    source_refs: list[dict[str, str]] | None = None,
    people: list[str] | None = None,
    task_id: str = "",
    now: float = NOW,
) -> open_items.Item:
    return open_items.add(
        database,
        {
            "goal_key": goal_key,
            "text": text,
            "done_when": done_when,
            "next": "Follow up.",
            "waiting_on": "them",
            "check_at": check_at,
            "deadline": deadline,
            "people": people or [],
            "source_refs": source_refs or [],
        },
        evidence="Seeded from user request.",
        task_id=task_id,
        now=now,
    )


def test_before_vs_after_ungrounded_and_draft_only_closes_blocked() -> None:
    with closing(connect()) as database:
        task = asked(database, "Track Acme contract", now=NOW)
        ungrounded_item = _seed(
            database, "acme-msa", "Chase Acme Corp for signed Q4 MSA", task_id=task.id
        )
        grounded_item = _seed(
            database,
            "hooli-invoice",
            "Collect Hooli Q4 invoice payment",
            source_refs=[
                {
                    "source": "mail.thread",
                    "connection_id": "gmail-1",
                    "resource": "thread-hooli-1",
                }
            ],
            task_id=task.id,
        )

        bad_cases = [
            (ungrounded_item, "", False, False),
            (ungrounded_item, "done", False, False),
            (ungrounded_item, "Drafted reply to Acme and left a draft in Gmail.", False, False),
            (ungrounded_item, "Assumed done, will check later.", False, False),
            (grounded_item, "Left a draft email for Hooli finance.", False, False),
            (ungrounded_item, "Customer probably signed by now.", False, False),
        ]
        before_blocked = sum(1 for _, ev, _, _ in bad_cases if not ev.strip())
        after_blocked = sum(
            1
            for item, ev, confirmed, directed in bad_cases
            if open_item_health.close_gate_problem(
                database,
                item,
                evidence=ev,
                source_refs=open_items.view(item)["source_refs"],
                user_confirmed=confirmed,
                user_directed=directed,
            )
            is not None
        )

        assert before_blocked == 1
        assert after_blocked == len(bad_cases)

        assert (
            open_item_health.close_gate_problem(
                database,
                grounded_item,
                evidence="Hooli finance confirmed wire #9921 cleared.",
                source_refs=open_items.view(grounded_item)["source_refs"],
                user_confirmed=False,
                user_directed=False,
            )
            is None
        )
        assert (
            open_item_health.close_gate_problem(
                database,
                ungrounded_item,
                evidence="User confirmed Acme signed the Q4 MSA on the call.",
                source_refs=[],
                user_confirmed=True,
                user_directed=False,
            )
            is None
        )


def test_before_vs_after_orphan_guard_and_stuck_overdue_escalation() -> None:
    with closing(connect()) as database:
        task = asked(database, "Track vendor audit", now=NOW)
        active = _seed(
            database,
            "vendor-soc2",
            "Complete vendor SOC2 questionnaire",
            check_at=FUTURE,
            deadline=PAST,
            task_id=task.id,
        )
        orphan = _seed(
            database,
            "orphan-quote",
            "Wait on Dana revised quote",
            check_at=None,
            task_id=task.id,
        )

        problem = open_item_health.orphan_clear_problem(
            database,
            active,
            {**open_items.view(active), "check_at": None},
            now=NOW,
        )
        assert problem is not None
        assert "check_at" in problem or "Next check" in problem

        orphans = open_item_health.find_orphans(database, NOW)
        assert [item.id for item in orphans] == [orphan.id]

        healed = open_item_health.heal_orphans(database, NOW, grace_seconds=0.0)
        assert healed == [orphan.id]
        refreshed = open_items.get(database, orphan.id)
        assert refreshed is not None and refreshed.check_at is not None and refreshed.check_at > NOW
        assert open_item_health.find_orphans(database, NOW) == []

        for idx in range(open_item_health.STUCK_CHECK_THRESHOLD):
            open_item_health.record_attempt(
                database,
                active.id,
                summary=f"Checked inbox attempt {idx + 1}",
                outcome="no_progress",
                evidence="No reply from vendor security team.",
                task_id=task.id,
                now=NOW + idx * 60,
            )

        health = open_item_health.health_of(database, active.id)
        assert health is not None
        assert health.checks_without_progress == open_item_health.STUCK_CHECK_THRESHOLD
        assert health.escalated_at is not None

        escalations = open_item_health.escalations_due(database, NOW + 600)
        by_id = {esc.item_id: esc for esc in escalations}
        assert active.id in by_id
        assert any("stuck" in reason for reason in by_id[active.id].reasons)
        assert any("overdue" in reason for reason in by_id[active.id].reasons)

        block = open_items_file.block_of(database, active.id, now=NOW + 600)
        assert block is not None
        assert "- Attention:" in block
        assert "stuck" in block and "overdue" in block

        open_item_health.record_attempt(
            database,
            active.id,
            summary="Vendor returned signed SOC2 annex",
            outcome="progressed",
            evidence="Annex PDF received.",
            task_id=task.id,
            now=NOW + 700,
        )
        recovered = open_item_health.health_of(database, active.id)
        assert recovered is not None
        assert recovered.checks_without_progress == 0
        assert recovered.last_progress_at == NOW + 700


def test_before_vs_after_steps_and_attempts_survive_next_overwrites() -> None:
    with closing(connect()) as database:
        task = asked(database, "Close Acme pilot", now=NOW)
        item = _seed(database, "acme-pilot", "Close Acme pilot contract", task_id=task.id)
        open_item_health.replace_steps(
            database,
            item.id,
            [
                {"title": "Send pricing sheet", "status": "done"},
                {"title": "Legal redline review", "status": "open", "note": "With counsel"},
                {"title": "Collect countersignature", "status": "blocked", "note": "Needs CFO"},
            ],
            now=NOW,
        )
        open_item_health.record_attempt(
            database,
            item.id,
            summary="Sent redlines to Acme legal",
            outcome="progressed",
            evidence="Email thread updated.",
            task_id=task.id,
            now=NOW + 120,
        )

        updated = open_items.change(
            database,
            item.id,
            item.revision,
            {"next": "Ping Acme legal Thursday morning."},
            evidence="Advanced next action.",
            task_id=task.id,
            now=NOW + 240,
        )
        assert updated.next == "Ping Acme legal Thursday morning."

        steps = open_item_health.steps_of(database, item.id)
        attempts = open_item_health.attempts_of(database, item.id)
        assert [(s.title, s.status) for s in steps] == [
            ("Send pricing sheet", "done"),
            ("Legal redline review", "open"),
            ("Collect countersignature", "blocked"),
        ]
        assert len(attempts) == 1 and attempts[0].summary == "Sent redlines to Acme legal"

        block = open_items_file.block_of(database, item.id, now=NOW + 240)
        assert block is not None
        assert (
            "- Steps: [x] Send pricing sheet; [ ] Legal redline review (With counsel); "
            "[!] Collect countersignature (Needs CFO)" in block
        )
        assert "- Attempts:" in block
        assert "Sent redlines to Acme legal" in block

        parsed = open_items_file.parse(block, now=NOW + 240)
        assert parsed.item_id == item.id


def _seed_corpus(database: Any, task_id: str) -> list[open_items.Item]:
    specs = (
        (
            "acme-msa",
            "Chase Acme Corp for signed Q4 MSA",
            "Acme returns countersigned Q4 MSA",
            ["Jordan Lee"],
        ),
        (
            "hooli-inv",
            "Collect Hooli overdue invoice payment",
            "Wire payment confirmed in bank",
            ["Marco Silva"],
        ),
        ("sasha-pr", "Get Sasha pull request #42 merged", "PR #42 merged to main", ["Sasha"]),
        (
            "offsite-venue",
            "Book Q1 offsite conference hotel venue",
            "Hotel contract deposit paid",
            ["Priya"],
        ),
        (
            "vendor-soc2",
            "Finish vendor SOC2 compliance audit questionnaire",
            "Infosec approves vendor",
            ["Dana"],
        ),
    )
    items = [
        _seed(database, key, text, done_when=done, people=people, task_id=task_id)
        for key, text, done, people in specs
    ]
    for item in items:
        assert open_item_search.sync_embedding(
            database, item, now=NOW, embedder=_topic_embedder, model_name="test-topic-v1"
        )
    return items


def test_before_vs_after_paraphrased_duplicate_guard_and_recall_at_3() -> None:
    with closing(connect()) as database:
        task = asked(database, "Track deals", now=NOW)
        items = _seed_corpus(database, task.id)

        dups_semantic = open_item_search.find_near_duplicates(
            database,
            text="Follow up with Acme Corp on Q4 MSA signature",
            done_when="Signed agreement received from Acme",
            embedder=_topic_embedder,
        )
        assert dups_semantic and dups_semantic[0].item.id == items[0].id

        dups_lexical = open_item_search.find_near_duplicates(
            database,
            text="Follow up with Acme Corp on Q4 MSA signature",
            done_when="Signed agreement received from Acme",
            embedder=None,
        )
        assert dups_lexical and dups_lexical[0].item.id == items[0].id

        bypassed = open_item_search.find_near_duplicates(
            database,
            text="Follow up with Acme Corp on Q4 MSA signature",
            separate_from=frozenset({items[0].id}),
            embedder=_topic_embedder,
        )
        assert bypassed == []

        paraphrased_queries = [
            ("legal agreement redline status for Acme", items[0].id),
            ("unpaid billing wire from Hooli", items[1].id),
            ("code branch lint review with Sasha", items[2].id),
            ("catering and hotel space for team retreat", items[3].id),
            ("infosec security compliance review", items[4].id),
        ]

        before_hits = 0
        after_hits = 0
        for query, expected_id in paraphrased_queries:
            legacy = cast(
                list[dict[str, Any]], open_items.read(database, query=query, limit=3)["items"]
            )
            if any(row["id"] == expected_id for row in legacy):
                before_hits += 1
            hybrid = open_item_search.search(database, query, limit=3, embedder=_topic_embedder)
            if any(hit.item.id == expected_id for hit in hybrid):
                after_hits += 1

        before_recall = before_hits / len(paraphrased_queries)
        after_recall = after_hits / len(paraphrased_queries)
        assert before_recall < 0.5
        assert after_recall == pytest.approx(1.0)


def test_forget_all_clears_all_four_watertight_tables() -> None:
    with closing(connect()) as database:
        task = asked(database, "Track Acme", now=NOW)
        item = _seed(database, "acme-forget", "Chase Acme signed contract", task_id=task.id)
        open_item_health.replace_steps(
            database, item.id, [{"title": "Send copy", "status": "open"}], now=NOW
        )
        open_item_health.record_attempt(
            database,
            item.id,
            summary="Checked email",
            outcome="no_progress",
            evidence="Nothing yet.",
            task_id=task.id,
            now=NOW,
        )
        open_item_search.sync_embedding(
            database, item, now=NOW, embedder=_topic_embedder, model_name="test-topic-v1"
        )

        open_items.forget_all(database)

        for table in (
            "open_item_steps",
            "open_item_attempts",
            "open_item_embeddings",
            "open_item_watch_health",
        ):
            assert database.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
