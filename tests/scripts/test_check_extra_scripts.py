"""Tests for `scripts/check_extra_scripts.py`."""

from __future__ import annotations

from pathlib import Path

from scripts import check_extra_scripts


def test_js_targets_finds_scripts_and_cloud_computer_excluding_node_modules(tmp_path: Path) -> None:
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "release.mjs").write_text("export const x = 1;\n", encoding="utf-8")
    (tmp_path / "cloud_computer" / "run_code").mkdir(parents=True)
    (tmp_path / "cloud_computer" / "run_code" / "worker.mjs").write_text(
        "export const y = 2;\n", encoding="utf-8"
    )
    (tmp_path / "cloud_computer" / "run_code" / "node_modules" / "pkg").mkdir(parents=True)
    (tmp_path / "cloud_computer" / "run_code" / "node_modules" / "pkg" / "bad.js").write_text(
        "this is not valid js {{{", encoding="utf-8"
    )

    found = [p.relative_to(tmp_path).as_posix() for p in check_extra_scripts.js_targets(tmp_path)]
    assert found == ["scripts/release.mjs", "cloud_computer/run_code/worker.mjs"]
    assert check_extra_scripts.check_node_syntax(tmp_path) == []


def test_check_node_syntax_catches_invalid_js(tmp_path: Path) -> None:
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "broken.mjs").write_text("function ( { }\n", encoding="utf-8")
    failures = check_extra_scripts.check_node_syntax(tmp_path)
    assert len(failures) == 1
    assert "scripts/broken.mjs" in failures[0]


def test_check_bun_lint_catches_cloud_computer_warning(tmp_path: Path) -> None:
    cloud = tmp_path / "cloud_computer"
    (cloud / "cloud_computer" / "in_page").mkdir(parents=True)
    (cloud / ".oxlintrc.json").write_text(
        '{"env": {"es2022": true, "browser": true}, "rules": {"no-empty": "error"}}\n',
        encoding="utf-8",
    )
    (cloud / "cloud_computer" / "in_page" / "bad.js").write_text(
        "try { doWork(); } catch {}\n", encoding="utf-8"
    )
    failures = check_extra_scripts.check_bun_lint(tmp_path, required=False)
    if check_extra_scripts.shutil.which("bun"):
        assert failures
        assert "no-empty" in failures[0]
