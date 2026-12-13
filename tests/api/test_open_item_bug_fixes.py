"""API/tool regression tests for open-items bugs across creation, editing, merging, and closing."""

import json
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.proactive import next_check_wakes, round_messages
from atlas.store import (
    approvals,
    card_moments,
    open_item_health,
    open_item_notes,
    open_item_routines,
    open_item_search,
    open_items,
    open_items_file,
    routines,
)
from atlas.store.db import connect, transaction
from tests.api.google_accounts import connect_google
from tests.api.open_item_steps import perform
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail
from tests.store.work_origins import NOW, asked

ACCOUNT = "user@acme.com"
BLOCK = (
    "## {heading}{id}\n"
    "- Done when: {done_when}\n"
    "- Deadline: {deadline}\n"
    "- Opened: 2026-10-09\n"
    "- People: {people}\n"
    "- Whose move: {move}\n"
    "- Tracking: active\n"
    "- Next check: {next_check}\n"
)


def _block(
    heading: str,
    *,
    item_id: str = "",
    done_when: str = "Confirmed complete.",
    deadline: str = "none",
    people: str = "Jordan",
    move: str = "them",
    next_check: str = "2026-10-12 09:00 (check status)",
    sources: str = "",
    notes: str = "",
) -> str:
    text = BLOCK.format(
        heading=heading,
        id=f" (id: {item_id})" if item_id else "",
        done_when=done_when,
        deadline=deadline,
        people=people,
        move=move,
        next_check=next_check,
    )
    if sources:
        text += f"- Sources: {sources}\n"
    if notes:
        text += f"\n{notes}\n"
    return text


def _outputs(fake_openai: FakeOpenAI) -> list[dict[str, Any]]:
    return [
        json.loads(part["output"])
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]


def test_search_email_threads_and_email_alias_resolve_to_canonical_mail_thread(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    connection_id = connect_google(rpc, browser, fake_google, ACCOUNT)
    fake_google.mailbox(ACCOUNT).add(
        Mail("thread-search-1", "Priya <priya@acme.com>", "VISA Prep", text="See attached.")
    )
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("SearchEmailThreads", {"subject": "VISA Prep"}))
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            {
                "action": "write",
                "block": _block(
                    "Review VISA Prep email",
                    sources=f"email · {ACCOUNT} · thread-search-1",
                ),
                "evidence": "Found Priya's VISA Prep email.",
            },
        )
    )
    fake_openai.reply("Tracked.")
    rpc.submit(session, "Track Priya's VISA Prep email.")

    written = _outputs(fake_openai)[-1]
    assert "error" not in written, written
    assert written["item"]["source_refs"] == [
        {"source": "mail.thread", "connection_id": connection_id, "resource": "thread-search-1"}
    ]


def test_unverified_email_alias_is_refused(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    connect_google(rpc, browser, fake_google, ACCOUNT)
    session = rpc.call("session.create")["session_id"]
    refused = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block(
                "Fabricated thread item",
                sources=f"email · {ACCOUNT} · never-read-thread",
            ),
            "evidence": "Trying an unverified email alias.",
        },
    )
    assert "error" in refused
    assert "never-read-thread" in refused["error"]


def test_post_deadline_cleanup_check_allowed_after_user_was_told(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    now = clock().timestamp()
    dl = datetime.fromtimestamp(now + 1800, UTC).strftime("%Y-%m-%d %H:%M")
    before_dl = datetime.fromtimestamp(now + 900, UTC).strftime("%Y-%m-%d %H:%M")
    after_dl = datetime.fromtimestamp(now + 2400, UTC).strftime("%Y-%m-%d %H:%M")
    created = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block(
                "Halo Competition spot",
                move="user",
                deadline=dl,
                next_check=f"{before_dl} (warn before deadline)",
            ),
            "evidence": "Tracked deadline.",
        },
    )
    item_id = created["item"]["id"]
    with closing(connect()) as database:
        open_item_notes.told(database, item_id, "card-1", "Under an hour left", now)

    updated = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "id": item_id,
            "version": created["version"],
            "old_string": f"- Next check: {before_dl} (warn before deadline)",
            "new_string": f"- Next check: {after_dl} (deadline passed; close item)",
            "evidence": "User already warned; check right after deadline to close.",
        },
    )
    assert "error" not in updated, updated


def test_cross_source_near_duplicate_is_caught() -> None:
    with closing(connect()) as database:
        existing = open_items.add(
            database,
            {
                "goal_key": "deepseek-eso-965",
                "text": "Top up Atlas's DeepSeek balance",
                "done_when": "DeepSeek balance topped up above $30.",
                "waiting_on": "user",
                "check_at": NOW + 3600,
                "source_refs": [
                    {"source": "linear", "connection_id": "atlas", "resource": "ESO-965"}
                ],
            },
            evidence="Linear issue ESO-965.",
            task_id="",
            now=NOW,
        )
        dups = open_item_search.find_near_duplicates(
            database,
            text="Top up Atlas's DeepSeek balance",
            done_when="DeepSeek balance topped up above $30.",
            source_refs=[
                {"source": "mail.thread", "connection_id": "gmail-1", "resource": "paypal-1"}
            ],
        )
        assert dups and dups[0].item.id == existing.id


def test_merge_rejects_missing_or_self_target(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session = rpc.call("session.create")["session_id"]
    dup = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block("Refill DeepSeek credits"),
            "evidence": "Tracked.",
        },
    )["item"]["id"]

    bad_missing = perform(
        fake_openai,
        rpc,
        session,
        {"action": "close", "id": dup, "why": "merged into doesnotexist", "evidence": "Merging."},
    )
    assert "error" in bad_missing
    bad_self = perform(
        fake_openai,
        rpc,
        session,
        {"action": "close", "id": dup, "why": f"merged into {dup}", "evidence": "Self merge."},
    )
    assert "error" in bad_self


def test_merge_transfers_routines_notes_sources_steps_and_attempts(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    now = clock().timestamp()
    kept = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block("Top up DeepSeek balance", sources="linear · ESO-965"),
            "evidence": "Primary item.",
        },
    )["item"]["id"]
    dup = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block("Refill DeepSeek credits", sources="file · saved/deepseek.txt"),
            "separate_from": [kept],
            "steps": [{"title": "Verify balance", "status": "open"}],
            "attempt": {
                "summary": "Checked console",
                "outcome": "no_progress",
                "evidence": "Balance still low.",
            },
            "evidence": "Duplicate item.",
        },
    )["item"]["id"]

    with closing(connect()) as database:
        open_item_notes.told(database, dup, "card-dup", "DeepSeek low", now)
        routine = routines.save(
            database,
            routine_id=None,
            name="Check DeepSeek balance",
            instruction="Check balance.",
            schedule="0 9 * * *",
            timezone="UTC",
            enabled=True,
            next_at=now + 3600,
            now=now,
        )
        database.execute("UPDATE routines SET origin='task_continuation' WHERE id=?", (routine.id,))
        database.execute(
            "INSERT INTO routine_automation(routine_id,subject,reason,goal,completion_condition,"
            "scope_json,match_key,state) "
            "VALUES(?,'deepseek','Check balance','Top up','Topped up','{}','deepseek-mk','active')",
            (routine.id,),
        )
        open_item_routines.tie(database, dup, routine.id, now)
        database.commit()

    merged = perform(
        fake_openai,
        rpc,
        session,
        {"action": "close", "id": dup, "why": f"merged into {kept}", "evidence": "Same top-up."},
    )
    assert "error" not in merged, merged
    assert merged.get("stopped_routines") == []

    with closing(connect()) as database:
        r_after = routines.find(database, routine.id)
        assert r_after is not None and r_after.enabled
        links = database.execute(
            "SELECT item_id, stopped_at FROM open_item_routines WHERE routine_id=?", (routine.id,)
        ).fetchall()
        assert links == [(kept, None)]
        assert open_item_notes.lines(database, kept, "told")
        kept_item = open_items.get(database, kept)
        assert kept_item is not None and "saved/deepseek.txt" in kept_item.sources_json
        assert len(open_item_health.steps_of(database, kept)) == 1
        assert len(open_item_health.attempts_of(database, kept)) == 1


def test_no_block_write_preserves_past_check_and_kept_snippet_edit_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _no_wakes(*_args: Any, **_kwargs: Any) -> None:
        return None

    monkeypatch.setattr(next_check_wakes, "start_due", _no_wakes)
    session = rpc.call("session.create")["session_id"]
    now = clock().timestamp()
    soon = datetime.fromtimestamp(now + 60, UTC).strftime("%Y-%m-%d %H:%M")
    created = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block("Past check edit test", next_check=f"{soon} (check soon)"),
            "evidence": "Created.",
        },
    )
    item_id = created["item"]["id"]
    original_check = created["item"]["check_at"]

    # Advance clock past the item's check_at without a background Comeback mutating the revision.
    clock.now += timedelta(minutes=10)
    updated = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "id": item_id,
            "version": created["version"],
            "steps": [{"title": "Step 1", "status": "open"}],
            "evidence": "Added checklist step.",
        },
    )
    assert "error" not in updated, updated
    assert updated["item"]["check_at"] == original_check

    # Editing a code-managed KEPT line via old_string/new_string must be refused, not no-op.
    bad_kept = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "id": item_id,
            "version": updated["version"],
            "old_string": "- Live card: none",
            "new_string": "- Live card: fake-card",
            "evidence": "Trying to edit Live card.",
        },
    )
    assert "error" in bad_kept


def test_close_gate_blocks_bare_filler_even_with_sources_and_allows_sent_draft(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    created = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block(
                "Hooli invoice close test",
                sources="mail.thread · gmail-1 · thread-hooli",
            ),
            "evidence": "Tracked invoice.",
        },
    )
    item_id = created["item"]["id"]

    # Bare filler "done" must be refused even though item has source_refs and user_directed=True!
    bare = perform(
        fake_openai,
        rpc,
        session,
        {"action": "close", "id": item_id, "why": "done", "evidence": "done"},
    )
    assert "error" in bare

    # Legitimate evidence mentioning a previously drafted reply that was sent must succeed.
    sent = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "close",
            "id": item_id,
            "why": "done",
            "evidence": "Sent the drafted reply and Hooli confirmed payment received.",
        },
    )
    assert "error" not in sent, sent
    assert sent["item"]["status"] == "fulfilled"


def test_hybrid_read_accepts_limit_and_include_closed_params(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    created = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "write",
            "block": _block("Collect Hooli overdue invoice"),
            "evidence": "Tracked.",
        },
    )
    item_id = created["item"]["id"]
    perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "close",
            "id": item_id,
            "why": "done",
            "user_confirmed": True,
            "evidence": "User confirmed paid.",
        },
    )
    found = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "read",
            "query": "unpaid billing Hooli",
            "limit": 3,
            "include_closed": True,
        },
    )
    assert "error" not in found, found
    assert any(m["id"] == item_id for m in found["matches"])


def test_open_items_md_filters_expired_live_cards_and_lists_all_live_cards() -> None:
    with closing(connect()) as database:
        item = open_items.add(
            database,
            {
                "goal_key": "multi-card",
                "text": "DeepSeek top up",
                "done_when": "Topped up.",
                "waiting_on": "user",
                "check_at": NOW + 3600,
            },
            evidence="Tracked.",
            task_id="",
            now=NOW,
        )
        t1 = asked(database, "Card 1", now=NOW)
        t2 = asked(database, "Card 2", now=NOW + 1)
        t3 = asked(database, "Expired card", now=NOW - 7200)
        for tid, title, shown in (
            (t1.id, "Card 1", NOW),
            (t2.id, "Card 2", NOW + 1),
            (t3.id, "Expired", NOW - 7200),
        ):
            database.execute(
                "INSERT INTO execution_cards(task_id,title,scheduled_at,shown_at,visible,"
                "origin_kind,open_item_id) VALUES(?,?,?,?,1,'event',?)",
                (tid, title, shown, shown, item.id),
            )
            database.execute("UPDATE tasks SET status='completed' WHERE id=?", (tid,))
        card_moments.keep(database, t3.id, NOW - 3600, "expired earlier")
        card_moments.keep(database, t1.id, NOW + 7200, "end of day")
        card_moments.keep(database, t2.id, NOW + 7200, "end of day")
        database.commit()

        open_items_file.write(database, now=NOW)
        content = paths.open_items_file().read_text()
        assert t1.id in content and t2.id in content
        assert t3.id not in content


def test_open_item_notes_does_not_write_file_on_rolled_back_transaction() -> None:
    with closing(connect()) as database:
        item = open_items.add(
            database,
            {
                "goal_key": "rollback-test",
                "text": "Rollback test",
                "done_when": "Done.",
                "waiting_on": "user",
                "check_at": NOW + 3600,
            },
            evidence="Tracked.",
            task_id="",
            now=NOW,
        )
        try:
            with transaction(database):
                open_item_notes.told(database, item.id, "card-ghost", "Ghost card", NOW)
                raise RuntimeError("boom")
        except RuntimeError:
            pass
        assert "Ghost card" not in paths.open_items_file().read_text()


def test_round_messages_omits_empty_next_field() -> None:
    with closing(connect()) as database:
        open_items.add(
            database,
            {
                "goal_key": "empty-next",
                "text": "Review contract",
                "done_when": "Signed.",
                "next": "",
                "waiting_on": "them",
                "check_at": NOW + 3600,
            },
            evidence="Tracked.",
            task_id="",
            now=NOW,
        )
        opening = round_messages.opening(database, None, NOW, now=NOW)
        assert "next:  ·" not in opening.text
        assert "next: \n" not in opening.text


def test_work_so_far_does_not_mark_completed_chat_turn_as_approval_waiting() -> None:
    with closing(connect()) as database:
        turn = asked(database, "Track Airbnb", now=NOW)
        item = open_items.add(
            database,
            {
                "goal_key": "airbnb-work",
                "text": "Book Airbnb",
                "done_when": "Booked.",
                "waiting_on": "user",
                "check_at": NOW + 3600,
            },
            evidence="Asked.",
            task_id=turn.id,
            now=NOW,
        )
        database.execute("UPDATE tasks SET status='completed' WHERE id=?", (turn.id,))
        approvals.create_card(
            database,
            session_id=turn.session_id,
            tool_call_id="unrelated-1",
            connection_id="local",
            account="",
            kind="auto_review.action",
            payload={},
            summary="Unrelated action",
            now=NOW + 60,
        )
        database.commit()
        block = open_items_file.block_of(database, item.id, now=NOW + 120)
        assert block is not None
        assert "approval waiting" not in block
