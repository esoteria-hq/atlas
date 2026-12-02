"""A model the user asked for reaches their own Claude Code or Codex as its own flag, and only
theirs: Atlas's coding agent works on the model relay's model alone."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from cloud_computer.claude_code import ClaudeCode
from cloud_computer.codex import Codex
from cloud_computer.contracts_coding import CodingJobStart
from cloud_computer.own_agents import Install


def test_a_requested_model_is_claude_codes_model_flag() -> None:
    program = ClaudeCode(Install(Path(__file__).parents[1] / "claude_code"))
    session = program.new_session()

    def command(model: str | None) -> str:
        return program.command(
            directory="~/coding-jobs/job-1",
            inbox="$HOME/i",
            output="$HOME/o",
            log="$HOME/l",
            session=session,
            resume=False,
            brief="",
            model=model,
        )

    named = command("opus")
    unnamed = command(None)

    assert "--model opus" in named
    assert "--model" not in unnamed


# Codex said it is signed in with the sign-in kept on the machine.
SIGNED_IN = [{"type": "atlas", "subtype": "signed_in", "by": "sign_in"}]


def test_a_requested_model_is_codexs_threads_model() -> None:
    program = Codex()
    (named,) = program.opening(
        SIGNED_IN,
        directory="/home/x/repo",
        session=None,
        resume=False,
        brief="",
        model="gpt-5-codex",
    ) or [{}]
    (unnamed,) = program.opening(
        SIGNED_IN, directory="/home/x/repo", session=None, resume=False, brief="", model=None
    ) or [{}]

    assert named["method"] == "thread/start"
    assert named["params"]["model"] == "gpt-5-codex"
    assert "model" not in unnamed["params"]


def test_atlas_coding_agent_takes_no_model_of_its_own() -> None:
    relay = {"base_url": "https://atlas.example.com/model-relay/dana/v1", "token": "t" * 32}
    start = {
        "job_id": "job-1",
        "session_id": "s",
        "task_id": "t",
        "trigger": "chat",
        "epoch": 1,
        "directory": "~/coding-jobs/job-1",
        "prompt": "Fix it.",
        "model_relay": relay,
    }

    with pytest.raises(ValidationError, match="model relay's model alone"):
        CodingJobStart.model_validate({**start, "model": "gpt-5"})
    with pytest.raises(ValidationError):
        CodingJobStart.model_validate({**start, "agent": "claude_code", "model": "op us"})
    assert CodingJobStart.model_validate({**start, "agent": "claude_code", "model": "opus"}).model
