"""CodeQL workflow and language selection: Swift uses a manual build, test trees stay excluded,
and pull requests scan only the languages they changed."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
import yaml
from codeql_languages import ALL_LANGUAGES, IGNORED_PREFIXES, languages_for, main
from release import ROOT

from tests.scripts.test_ci_workflows import WORKFLOWS, jobs_of, triggers

CODEQL_WORKFLOW = WORKFLOWS / "codeql.yml"
CODEQL_CONFIG = ROOT / ".github" / "codeql" / "codeql-config.yml"


def _selected_names(changed: list[str] | None) -> list[str]:
    return [job.language for job in languages_for(changed)]


def test_non_pr_and_config_changes_run_every_language() -> None:
    every = [job.language for job in ALL_LANGUAGES]

    assert _selected_names(None) == every
    assert _selected_names([".github/workflows/codeql.yml"]) == every
    assert _selected_names([".github/codeql/codeql-config.yml"]) == every
    assert _selected_names(["scripts/codeql_languages.py"]) == every


def test_pr_changes_select_only_matching_shipped_languages() -> None:
    assert _selected_names(["atlas/api/app.py"]) == ["python"]
    assert _selected_names(["desktop/src/renderer/App.tsx"]) == ["javascript-typescript"]
    assert _selected_names(["desktop/native/mac/Sources/atlas-helper/main.swift"]) == ["swift"]
    assert _selected_names(["desktop/native/windows/Program.cs"]) == ["csharp"]
    assert _selected_names([".github/workflows/ci.yml"]) == ["actions"]
    assert _selected_names(["atlas/api/app.py", "desktop/src/main/index.ts"]) == [
        "javascript-typescript",
        "python",
    ]


def test_pr_changes_only_to_docs_or_ignored_tests_run_no_languages() -> None:
    assert _selected_names(["docs/adr/2026-12-08-note.md"]) == []
    assert _selected_names(["tests/api/test_app.py"]) == []
    assert _selected_names(["desktop/tests/renderer/app.test.tsx"]) == []
    assert _selected_names(["cloud_computer/tests/test_browser.py"]) == []
    assert _selected_names(["evals/skill_picking/run.py"]) == []
    assert _selected_names(["infra/cloud-computer/conformance/teaching.py"]) == []
    assert _selected_names([".claude/skills/verify-atlas/atlas-verify.mjs"]) == []


def test_codeql_config_paths_ignore_matches_language_selector() -> None:
    config = yaml.safe_load(CODEQL_CONFIG.read_text())
    ignored = {f"{entry.rstrip('/')}/" for entry in config["paths-ignore"]}

    assert ignored == set(IGNORED_PREFIXES)


def test_codeql_workflow_uses_manual_swift_build_and_config_file() -> None:
    on = triggers(CODEQL_WORKFLOW)
    jobs = jobs_of(CODEQL_WORKFLOW)
    analyze = jobs["analyze"]
    steps = analyze["steps"]

    assert {"push", "pull_request", "schedule", "workflow_dispatch"} <= set(on)
    assert any(
        step.get("uses", "").startswith("github/codeql-action/init@")
        and step["with"]["config-file"] == "./.github/codeql/codeql-config.yml"
        and step["with"]["build-mode"] == "${{ matrix.build-mode }}"
        for step in steps
    )
    assert any(
        step.get("if") == "matrix.language == 'swift'"
        and "swiftc " in step.get("run", "")
        and "Sources/Nemotron3" in step.get("run", "")
        and "Sources/atlas-helper" in step.get("run", "")
        for step in steps
    )
    assert any(
        step.get("uses", "").startswith("github/codeql-action/analyze@")
        and step["with"]["category"] == "/language:${{ matrix.language }}"
        for step in steps
    )
    assert all(
        job.build_mode == ("manual" if job.language == "swift" else "none") for job in ALL_LANGUAGES
    )


def test_mac_helper_package_matches_direct_swiftc_codeql_build() -> None:
    package = (ROOT / "desktop" / "native" / "mac" / "Package.swift").read_text()

    assert ".package(" not in package
    assert 'name: "Nemotron3"' in package
    assert 'name: "atlas-helper"' in package


def test_every_workflow_declares_explicit_top_level_permissions() -> None:
    for workflow in sorted(WORKFLOWS.glob("*.yml")):
        doc = yaml.safe_load(workflow.read_text())
        assert isinstance(doc.get("permissions"), dict) and doc["permissions"], workflow.name


def test_push_event_scopes_to_changed_languages_and_fails_open_when_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=tmp_path, check=True, capture_output=True, text=True
        ).stdout.strip()

    git("init", "-q", "-b", "main")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    (tmp_path / "README.md").write_text("Atlas\n")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    before = git("rev-parse", "HEAD")
    (tmp_path / "atlas").mkdir()
    (tmp_path / "atlas/app.py").write_text("x = 1\n")
    git("add", "-A")
    git("commit", "-q", "-m", "python change")

    out = tmp_path / "out"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    monkeypatch.setenv("PUSH_BEFORE", before)
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    assert main() == 0
    lines = dict(line.split("=", 1) for line in out.read_text().splitlines())
    assert [entry["language"] for entry in json.loads(lines["matrix"])] == ["python"]

    out.unlink()
    monkeypatch.setenv("PUSH_BEFORE", "0" * 40)
    assert main() == 0
    lines = dict(line.split("=", 1) for line in out.read_text().splitlines())
    assert [entry["language"] for entry in json.loads(lines["matrix"])] == [
        job.language for job in ALL_LANGUAGES
    ]
