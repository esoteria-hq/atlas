"""Unit tests for skill suggestion installation error classification."""

import base64
from contextlib import closing
from typing import Any

import pytest

from atlas.approvals import skill_suggestions
from atlas.skills import catalog, management
from atlas.store import sessions
from atlas.store.db import connect

NAME = "weekly-pipeline-email"


def _install_personal(name: str = NAME) -> str:
    text = f'---\nname: {name}\ndescription: "Use for Monday pipeline."\n---\n\n# Steps\n1. Old.\n'
    management.install({"SKILL.md": base64.b64encode(text.encode()).decode()})
    version = skill_suggestions.version_of(name)
    assert version is not None
    return version


def _save_update(version: str, *, body: str = "# Steps\n1. New.") -> Any:
    with closing(connect()) as database:
        sessions.create_session(database, "s-job", source="job", model="m", now=100.0)
        return skill_suggestions.save_now(
            database,
            session_id="s-job",
            tool_call_id="tc-1",
            action="update",
            name=NAME,
            description="Use for Monday pipeline.",
            body=body,
            why="Corrected twice this week.",
            now=100.0,
            version=version,
        )


def test_update_oversized_body_returns_refused_not_changed() -> None:
    version = _install_personal()
    oversized = "x" * (catalog.MAX_FILE + 100)

    card = _save_update(version, body=oversized)

    assert card.status == "failed"
    assert card.problem == skill_suggestions.REFUSED


@pytest.mark.parametrize(
    "message",
    [
        "This skill file exceeds the size limit.",
        "Skill package files must have safe relative names.",
        "Use a skill name with lowercase letters, numbers and hyphens.",
    ],
)
def test_update_non_version_value_error_returns_refused(
    monkeypatch: pytest.MonkeyPatch, message: str
) -> None:
    version = _install_personal()

    def refuse(*_: Any, **__: Any) -> str:
        raise ValueError(message)

    monkeypatch.setattr(management, "install", refuse)

    card = _save_update(version)

    assert card.status == "failed"
    assert card.problem == skill_suggestions.REFUSED


@pytest.mark.parametrize(
    "message",
    [
        "This skill exists or changed. Inspect its version before replacing it.",
        "The inspected skill is no longer present.",
    ],
)
def test_update_version_mismatch_value_error_returns_changed(
    monkeypatch: pytest.MonkeyPatch, message: str
) -> None:
    version = _install_personal()

    def mismatch(*_: Any, **__: Any) -> str:
        raise ValueError(message)

    monkeypatch.setattr(management, "install", mismatch)

    card = _save_update(version)

    assert card.status == "failed"
    assert card.problem == skill_suggestions.CHANGED


def test_update_os_error_returns_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    version = _install_personal()

    def disk_error(*_: Any, **__: Any) -> str:
        raise OSError("No space left on device")

    monkeypatch.setattr(management, "install", disk_error)

    card = _save_update(version)

    assert card.status == "failed"
    assert card.problem == skill_suggestions.REFUSED
