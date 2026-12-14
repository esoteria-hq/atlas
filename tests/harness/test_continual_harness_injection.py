"""State-fingerprinted continual harness digest injection in Task notes and Subagent prompts."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from atlas.harness import session_context, subagent_prompt
from atlas.harness.task_note import HARNESS_NOTES_HEADING, task_note
from atlas.memory import continual_harness
from atlas.source_evidence import ContextNote, context_of
from atlas.store import rolodex_forgotten, sessions, tasks
from atlas.store.db import connect
from atlas.store.sessions import Message, StoredNote

AT = datetime(2026, 12, 13, 14, 0, tzinfo=UTC)
NOW = AT.timestamp()


def _commit(
    database: sqlite3.Connection,
    edits: list[continual_harness.HarnessEdit],
    *,
    now: float = NOW,
) -> continual_harness.CommitResult:
    return continual_harness.commit_refinement(
        database,
        trigger="test",
        rationale="Add learned operational rule",
        expected_outcome="Improved runtime guidance",
        edits=edits,
        now=now,
    )


def _with_note(message: Message, note: ContextNote) -> Message:
    return Message(
        role=message.role,
        content=message.content,
        notes=(StoredNote(evidence=note.evidence_text(), trusted=note.trusted),),
    )


def _make_task(
    database: sqlite3.Connection,
    *,
    session_id: str,
    toolset: str = "chat",
    subagent_type: str | None = None,
    instruction: str = "Review HubSpot pipeline",
) -> tasks.Task:
    sessions.create_session(database, session_id, source="chat", model="gpt-6-luna", now=NOW)
    msg_id = sessions.add_message(database, session_id, Message("user", instruction), now=NOW)
    return tasks.begin(
        database,
        session_id=session_id,
        message_id=msg_id,
        instruction=instruction,
        trigger="chat",
        toolset=toolset,
        owner="test",
        subagent_type=subagent_type,
        now=NOW,
    )


def test_empty_harness_state_adds_zero_text_to_task_note_and_subagent_prompt() -> None:
    with closing(connect()) as database:
        note = task_note(
            database,
            None,
            frozen_prompt="<memory_context></memory_context>",
            tools=(),
            history=[Message("user", "Check HubSpot deals")],
            skill_note="",
            closing_request=None,
            reminding=False,
            as_of=AT,
        )
        assert note.context == ""
        assert context_of(note.evidence_text()) == ""
        assert "<learned_harness_notes>" not in note.trusted

    prompt = subagent_prompt.build(
        "knowledgeWork",
        tool_names={"Read", "WriteDocument"},
        assignment="Build the Q4 deck.",
        started_at=AT,
        zone=ZoneInfo("UTC"),
        user_name="Dana",
    )
    assert "<learned_harness_notes>" not in prompt
    _, ctx = session_context.split(prompt)
    assert ctx.endswith("Build the Q4 deck.\n\n</session_context>")


def _call_note(
    database: sqlite3.Connection,
    history: list[Message],
    *,
    task: tasks.Task | None = None,
    frozen_prompt: str = "<memory_context></memory_context>",
) -> ContextNote:
    return task_note(
        database,
        task,
        frozen_prompt=frozen_prompt,
        tools=(),
        history=history,
        skill_note="",
        closing_request=None,
        reminding=False,
        as_of=AT,
    )


def test_task_note_injects_once_dedups_unchanged_and_updates_on_new_fingerprint() -> None:
    with closing(connect()) as database:
        first_commit = _commit(
            database,
            [
                continual_harness.HarnessEdit(
                    action="create",
                    kind="harness_note",
                    id="hubspot-concise",
                    title="HubSpot summaries",
                    content="Include deal stage and renewal date in every HubSpot summary.",
                    scope="global",
                    target="crm:hubspot",
                )
            ],
        )
        user_turn_1 = Message("user", "Summarize our HubSpot deals")

        note_1 = _call_note(database, [user_turn_1])
        ref_1 = context_of(note_1.evidence_text())
        assert f"{HARNESS_NOTES_HEADING} fp={first_commit.fingerprint[:12]}]" in ref_1
        assert "<learned_harness_notes>" in ref_1
        assert "Include deal stage and renewal date in every HubSpot summary." in ref_1
        assert "<learned_harness_notes>" not in note_1.trusted

        history_after_1 = [
            _with_note(user_turn_1, note_1),
            Message("assistant", "Checking HubSpot now."),
            Message("user", "Any changes on Acme?"),
        ]
        note_2 = _call_note(database, history_after_1)
        ref_2 = context_of(note_2.evidence_text())
        assert HARNESS_NOTES_HEADING not in ref_2
        assert "<learned_harness_notes>" not in ref_2

        second_commit = _commit(
            database,
            [
                continual_harness.HarnessEdit(
                    action="update",
                    kind="harness_note",
                    id="hubspot-concise",
                    title="HubSpot summaries",
                    content="Include deal stage, renewal date, and ARR in every HubSpot summary.",
                    scope="global",
                    target="crm:hubspot",
                )
            ],
            now=NOW + 60,
        )
        assert second_commit.fingerprint != first_commit.fingerprint

        history_after_2 = [*history_after_1[:-1], _with_note(history_after_1[-1], note_2)]
        note_3 = _call_note(database, history_after_2)
        ref_3 = context_of(note_3.evidence_text())
        assert f"{HARNESS_NOTES_HEADING} fp={second_commit.fingerprint[:12]}]" in ref_3
        assert "and ARR in every HubSpot summary." in ref_3

        rb = continual_harness.rollback_refinement(
            database, second_commit.id, reason="Revert ARR change", now=NOW + 120
        )
        history_after_3 = [
            *history_after_2,
            Message("assistant", "Updated."),
            _with_note(Message("user", "Check again"), note_3),
        ]
        note_4 = _call_note(database, history_after_3)
        ref_4 = context_of(note_4.evidence_text())
        assert f"{HARNESS_NOTES_HEADING} fp={rb.fingerprint[:12]}]" in ref_4
        assert "Include deal stage and renewal date in every HubSpot summary." in ref_4


def test_task_note_re_emits_when_new_query_recalls_different_subset_under_same_fingerprint() -> (
    None
):
    with closing(connect()) as database:
        edits = [
            continual_harness.HarnessEdit(
                action="create",
                kind="harness_note",
                id=f"rule-{idx:02d}",
                title=f"Domain topic{idx:02d}",
                content=f"Operational guidance for specialized workflow keyword{idx:02d}.",
                scope="global",
            )
            for idx in range(12)
        ]
        committed = _commit(database, edits)

        msg_1 = Message("user", "Run workflow keyword00")
        note_1 = task_note(
            database,
            None,
            frozen_prompt="<memory_context></memory_context>",
            tools=(),
            history=[msg_1],
            skill_note="",
            closing_request=None,
            reminding=False,
            as_of=AT,
        )
        ref_1 = context_of(note_1.evidence_text())
        assert "keyword00" in ref_1
        assert f"fp={committed.fingerprint[:12]}]" in ref_1

        msg_2 = Message("user", "Now handle workflow keyword01 and keyword02 and keyword03")
        note_2 = task_note(
            database,
            None,
            frozen_prompt="<memory_context></memory_context>",
            tools=(),
            history=[_with_note(msg_1, note_1), Message("assistant", "Done."), msg_2],
            skill_note="",
            closing_request=None,
            reminding=False,
            as_of=AT,
        )
        ref_2 = context_of(note_2.evidence_text())
        assert f"fp={committed.fingerprint[:12]}]" in ref_2
        assert "keyword01" in ref_2
        assert "keyword02" in ref_2


def test_task_note_skips_tidy_up_and_memoryless_subagents_and_filters_forgotten() -> None:
    with closing(connect()) as database:
        _commit(
            database,
            [
                continual_harness.HarnessEdit(
                    action="create",
                    kind="harness_note",
                    id="acme-note",
                    title="Acme billing",
                    content="Verify Acme invoice numbers before sending.",
                    scope="global",
                ),
                continual_harness.HarnessEdit(
                    action="create",
                    kind="harness_note",
                    id="general-note",
                    title="Status updates",
                    content="Lead status updates with blockers.",
                    scope="global",
                ),
            ],
        )
        tidy_task = _make_task(database, session_id="s-tidy", toolset="tidy_up")
        subagent_task = _make_task(
            database, session_id="s-sub", toolset="child", subagent_type="executor"
        )
        for skipped_task in (tidy_task, subagent_task):
            note = task_note(
                database,
                skipped_task,
                frozen_prompt="Plain prompt without memory.",
                tools=(),
                history=[Message("user", "Run check")],
                skill_note="",
                closing_request=None,
                reminding=False,
                as_of=AT,
            )
            assert "<learned_harness_notes>" not in context_of(note.evidence_text())

        rolodex_forgotten.mark(
            database,
            [rolodex_forgotten.of_words("Acme")],
            now=NOW + 10,
        )
        filtered = task_note(
            database,
            None,
            frozen_prompt="<memory_context></memory_context>",
            tools=(),
            history=[Message("user", "Status update")],
            skill_note="",
            closing_request=None,
            reminding=False,
            as_of=AT,
        )
        ref = context_of(filtered.evidence_text())
        assert "Lead status updates with blockers." in ref
        assert "Acme" not in ref


def _build_worker(subagent_type: str, assignment: str) -> str:
    return subagent_prompt.build(
        subagent_type,
        tool_names=frozenset({"SearchEmailThreads", "WebSearch", "Read"}),
        assignment=assignment,
        started_at=AT,
        zone=ZoneInfo("UTC"),
        user_name="Dana",
        readonly=subagent_type == "proactiveResearcher",
    )


@pytest.mark.parametrize("subagent_type", ["knowledgeWork", "proactiveResearcher", "executor"])
def test_worker_subagent_prompts_inject_digest_in_session_context_without_changing_prefix(
    subagent_type: str,
) -> None:
    assignment = "Research Acme renewal terms and prepare summary."
    empty_prompt = _build_worker(subagent_type, assignment)
    empty_prefix, empty_ctx = session_context.split(empty_prompt)
    assert "<learned_harness_notes>" not in empty_prompt

    with closing(connect()) as database:
        _commit(
            database,
            [
                continual_harness.HarnessEdit(
                    action="create",
                    kind="harness_note",
                    id="renewal-checklist",
                    title="Renewal checks",
                    content="Cross-check contract end dates against billing emails.",
                    scope="global",
                    target="research",
                )
            ],
        )

    populated_prompt = _build_worker(subagent_type, assignment)
    populated_prefix, populated_ctx = session_context.split(populated_prompt)
    assert populated_prefix == empty_prefix
    assert "<learned_harness_notes>" not in populated_prefix
    assert "<learned_harness_notes>" in populated_ctx
    assert "Cross-check contract end dates against billing emails." in populated_ctx
    assert populated_ctx != empty_ctx


@pytest.mark.parametrize("media_type", ["watchVideo", "videoReview", "listenAudio"])
def test_media_only_subagents_stay_untouched(media_type: str) -> None:
    before = _build_worker(media_type, "Inspect the attached clip.")
    with closing(connect()) as database:
        _commit(
            database,
            [
                continual_harness.HarnessEdit(
                    action="create",
                    kind="harness_note",
                    id="clip-rule",
                    title="Clip note",
                    content="Always include timestamps when referencing clips.",
                    scope="global",
                )
            ],
        )
    after = _build_worker(media_type, "Inspect the attached clip.")
    assert after == before
    assert "<learned_harness_notes>" not in after


def test_coordinator_with_digest_in_frozen_prompt_avoids_turn_one_duplication() -> None:
    with closing(connect()) as database:
        _commit(
            database,
            [
                continual_harness.HarnessEdit(
                    action="create",
                    kind="harness_note",
                    id="coord-rule",
                    title="Coordinator pacing",
                    content="Batch parallel lookups before drafting replies.",
                    scope="global",
                )
            ],
        )
        frozen = subagent_prompt.build(
            "coordinator",
            tool_names=frozenset({"Task", "CheckSubagent"}),
            assignment="",
            started_at=AT,
            zone=ZoneInfo("UTC"),
            user_name="Dana",
            context=["<memory_context></memory_context>"],
        )
        assert "<learned_harness_notes>" in frozen
        coord_task = _make_task(
            database,
            session_id="s-coord",
            toolset="coordinator",
            subagent_type=None,
            instruction="",
        )
        first_note = task_note(
            database,
            coord_task,
            frozen_prompt=frozen,
            tools=(),
            history=[],
            skill_note="",
            closing_request=None,
            reminding=False,
            as_of=AT,
        )
        assert "<learned_harness_notes>" not in context_of(first_note.evidence_text())

        updated = _commit(
            database,
            [
                continual_harness.HarnessEdit(
                    action="update",
                    kind="harness_note",
                    id="coord-rule",
                    title="Coordinator pacing",
                    content="Batch parallel lookups and cap retries at two.",
                    scope="global",
                )
            ],
            now=NOW + 30,
        )
        later_note = task_note(
            database,
            coord_task,
            frozen_prompt=frozen,
            tools=(),
            history=[],
            skill_note="",
            closing_request=None,
            reminding=False,
            as_of=AT,
        )
        ref = context_of(later_note.evidence_text())
        assert f"{HARNESS_NOTES_HEADING} fp={updated.fingerprint[:12]}]" in ref
        assert "cap retries at two." in ref
