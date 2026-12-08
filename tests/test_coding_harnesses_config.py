"""Unit tests for open-source ACP harness validation, profile storage, and choice persistence."""

from __future__ import annotations

from pathlib import Path

import pytest

from atlas.coding_agent_kinds import (
    OPEN_SOURCE_ACP_PRESETS,
    AcpHarness,
    acp_slug,
    model_refused,
    validate_acp_harness,
    validate_state_dir,
    wire_agent,
)
from atlas.config_coding_agents import (
    acp_harness,
    agent_display_name,
    coding_harnesses_fingerprint,
    configured_acp_harnesses,
    remove_acp_harness,
    save_acp_harness,
)
from atlas.store import coding_agent_choices
from atlas.store.db import connect


def test_presets_all_pass_validation() -> None:
    assert len(OPEN_SOURCE_ACP_PRESETS) >= 3
    for preset in OPEN_SOURCE_ACP_PRESETS:
        assert validate_acp_harness(preset) is None
        assert acp_slug(preset.agent_id) == preset.id
        assert wire_agent(preset.agent_id) == "acp"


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


def test_save_load_update_and_remove_acp_harnesses(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    assert configured_acp_harnesses() == ()
    assert coding_harnesses_fingerprint() == ""

    goose = AcpHarness(
        id="goose",
        name="Goose",
        command="goose",
        args=("acp",),
        state_dirs=(".config/goose",),
        model="anthropic/claude-sonnet-4-5",
    )
    saved = save_acp_harness(goose)
    assert saved == (goose,)
    assert acp_harness("acp:goose") == goose
    assert agent_display_name("acp:goose") == "Goose"
    fp1 = coding_harnesses_fingerprint()
    assert fp1.startswith("acp:")

    updated = AcpHarness(
        id="goose",
        name="Goose Custom",
        command="/usr/local/bin/goose",
        args=("acp", "--debug"),
        state_dirs=(".config/goose",),
    )
    save_acp_harness(updated)
    assert configured_acp_harnesses() == (updated,)
    assert coding_harnesses_fingerprint() != fp1

    remove_acp_harness("acp:goose")
    assert configured_acp_harnesses() == ()
    assert coding_harnesses_fingerprint() == ""


def test_coding_agent_choices_migration_allows_pi_and_acp_harnesses(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    with connect() as db:
        coding_agent_choices.make_default(db, "pi", now=10.0)
        coding_agent_choices.remember_place(db, "pi", "mac", now=11.0)
        coding_agent_choices.remember_place(db, "acp:goose", "cloud_computer", now=12.0)
        choices = coding_agent_choices.read(db)
        assert choices.default == "pi"
        assert choices.place("pi") == "mac"
        assert choices.place("acp:goose") == "cloud_computer"

        coding_agent_choices.make_default(db, "acp:goose", now=13.0)
        assert coding_agent_choices.read(db).default == "acp:goose"

        coding_agent_choices.forget(db, "acp:goose")
        after = coding_agent_choices.read(db)
        assert after.default == "atlas"
        assert after.place("acp:goose") is None
        assert after.place("pi") == "mac"
