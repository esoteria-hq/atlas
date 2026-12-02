"""Recorded trust is local to one replay execution and cannot enable live tool effects."""

import asyncio
from contextlib import closing
from contextvars import copy_context
from dataclasses import asdict
from typing import Any

import pytest

from atlas import config
from atlas.harness import rerun_state, task_authority
from atlas.harness.agent import Agent
from atlas.store import task_directions
from atlas.store.db import connect
from atlas.tools.registry import ToolOutcome
from tests.fakes.fake_openai import FakeOpenAI
from tests.store.work_origins import asked

pytestmark = pytest.mark.anyio


def _answers(_name: str, _arguments: str) -> ToolOutcome:
    return ToolOutcome("{}", True, "Recorded")


def _authority() -> task_authority.Authority:
    return task_authority.Authority(
        origin="task_continuation",
        user_directions=[task_directions.Direction("Skip archived Acme", 17, "typed")],
        routine_mandate={"instruction": "Review Acme"},
        standing_purpose=None,
        accepted_quote={"status": "paid", "budget": 3},
        inherited_scope={"limits": ["Only Acme"]},
        trigger="Contract arrived",
        request_context="The selected Acme deal",
    )


@pytest.mark.parametrize("error", [RuntimeError, asyncio.CancelledError])
def test_replay_authority_is_exact_task_and_database_and_resets_after_failure(
    error: type[BaseException],
) -> None:
    with closing(connect()) as database, closing(connect()) as other:
        task = asked(database, "Original live request")
        unrelated = asked(database, "Unrelated live request")
        original = task_authority.of(database, task)
        authority = _authority()
        inherited = copy_context()
        with (
            pytest.raises(error),
            task_authority.replaying(database, task.id, authority, answers=_answers),
        ):
            assert task_authority.of(database, task) == authority
            inherited = copy_context()
            assert task_authority.of(database, unrelated).origin == "user_request"
            assert task_authority.of(other, task) == original
            raise error()
        assert task_authority.of(database, task) == original
        assert inherited.run(task_authority.of, database, task) == original


@pytest.mark.parametrize("missing", [False, True])
async def test_an_agent_cannot_use_replay_authority_without_the_same_recorded_answers(
    fake_openai: FakeOpenAI, missing: bool
) -> None:
    with closing(connect()) as database:
        agent = Agent(
            database,
            fake_openai.client(),
            language_model=config.language_model(),
            profile="dana",
            tool_answers=None if missing else lambda name, args: _answers(name, args),
        )
        task = agent.admit("replay", "Check Acme", trigger="job", toolset="chat")
        try:
            with (
                task_authority.replaying(database, task.id, _authority(), answers=_answers),
                pytest.raises(ValueError, match="same recorded tool answers"),
            ):
                agent.run(
                    task.session_id,
                    task.instruction,
                    trigger="job",
                    toolset="chat",
                    resume_task=task,
                )
        finally:
            await agent.aclose()
        assert not fake_openai.requests
        assert task_authority.of(database, task).origin == "atlas_initiated"


@pytest.mark.parametrize("change", ["version", "missing_field", "invalid_origin"])
def test_incomplete_or_legacy_authority_cannot_claim_exact_replay(change: str) -> None:
    state: dict[str, Any] = {"version": 2, "authority": asdict(_authority())}
    if change == "version":
        state["version"] = 1
    elif change == "missing_field":
        del state["authority"]["inherited_scope"]
    else:
        state["authority"]["origin"] = "unknown"
    assert rerun_state.authority(state) is None


@pytest.mark.parametrize("kind", ["typed", "spoken"])
def test_complete_authority_snapshot_preserves_direction_kind_and_optional_fields(
    kind: task_directions.InputKind,
) -> None:
    authority = _authority()
    authority.user_directions[0] = task_directions.Direction("Skip archived Acme", 17, kind)
    restored = rerun_state.authority({"version": 2, "authority": asdict(authority)})
    assert restored == authority
    assert restored is not None
    assert isinstance(restored.user_directions[0], task_directions.Direction)


def test_legacy_direction_snapshot_restores_as_spoken() -> None:
    saved = asdict(_authority())
    del saved["user_directions"][0]["input_kind"]
    restored = rerun_state.authority({"version": 2, "authority": saved})
    assert restored is not None
    assert restored.user_directions == [
        task_directions.Direction("Skip archived Acme", 17, "spoken")
    ]


def test_an_explicit_invalid_direction_kind_cannot_claim_replay_authority() -> None:
    saved = asdict(_authority())
    saved["user_directions"][0]["input_kind"] = "unknown"
    assert rerun_state.authority({"version": 2, "authority": saved}) is None
