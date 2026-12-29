"""Unit tests for open-source ACP harness validation, profile storage, and choice persistence."""

from __future__ import annotations

from pathlib import Path

import pytest

from atlas.coding_agent_kinds import (
    ATLAS,
    PI,
    AcpHarness,
    NoModel,
    model_refused,
    validate_acp_harness,
    validate_state_dir,
)
from atlas.store.db import connect


@pytest.mark.parametrize(
    "bad_dir",
    [
        "",
        "/etc/passwd",
        ".config/",
        "../.ssh",
        ".config/../.ssh",
        ".ssh",
        ".ssh/config",
        ".aws",
        ".gnupg",
        ".config",
        ".local",
        ".local/share",
        ".local/state",
        ".cache",
        ".config/gh",
        ".config/git",
        ".config/git/credentials",
        ".config/opencode",
        ".local/share/opencode",
        ".local/share/atlas-codex",
        ".local/share/atlas-claude-code",
        ".local/share/atlas-pi",
        ".claude",
        ".codex",
        ".pi",
        ".git",
        ".netrc",
        ".env",
        ".config/.env.local",
        "Documents",
        ".a/b/c/d/e",
    ],
)
def test_state_dir_validation_rejects_protected_and_malformed_paths(bad_dir: str) -> None:
    assert validate_state_dir(bad_dir) is not None


@pytest.mark.parametrize("good_dir", [".config/goose", ".cline", ".kimi", ".local/share/my-agent"])
def test_state_dir_validation_accepts_dedicated_dotfolders(good_dir: str) -> None:
    assert validate_state_dir(good_dir) is None


def test_harness_validation_rejects_reserved_slugs_and_shell_metacharacters() -> None:
    assert validate_acp_harness(AcpHarness(id="atlas", name="A", command="a")) is not None
    assert validate_acp_harness(AcpHarness(id="pi", name="Pi", command="pi")) is not None
    assert validate_acp_harness(AcpHarness(id="bad_id", name="Bad", command="x")) is not None
    assert (
        validate_acp_harness(AcpHarness(id="goose", name="Goose", command="goose; rm -rf /"))
        is not None
    )
    assert (
        validate_acp_harness(
            AcpHarness(id="goose", name="Goose", command="goose", args=("acp\nrm -rf /",))
        )
        is not None
    )


def test_model_refused_accepts_provider_slash_and_colon_models_for_acp() -> None:
    assert model_refused("acp:goose", "anthropic/claude-sonnet-4-5") is None
    assert model_refused("acp:goose", "ollama:qwen3-coder") is None
    assert model_refused("acp:goose", "bad model; rm") is not None


def test_without_a_model_only_blocks_atlas(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from atlas.memory.store import MemoryStore
    from atlas.tools.coding_job_asks import without_a_model
    from atlas.tools.tool_context import ServiceContext, ToolContext

    def _no_model(*, messages: bool) -> NoModel:
        del messages
        return NoModel("Add an API key.")

    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    with connect() as db:
        context = ToolContext(
            session_id="s-1",
            memory=MemoryStore(),
            database=db,
            services=ServiceContext(coding_wire=_no_model),
        )
        assert without_a_model(ATLAS, context, "Nothing started.") is not None
        assert without_a_model(PI, context, "Nothing started.") is None
        assert without_a_model("acp:goose", context, "Nothing started.") is None
