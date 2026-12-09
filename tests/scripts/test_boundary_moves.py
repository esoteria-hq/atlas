from pathlib import Path

from boundary_moves import (
    CLOUD_PYPROJECT,
    DESKTOP_LEFT_OFF,
    DESKTOP_LINT_CONFIG,
    DESKTOP_OXLINTRC,
    problems,
)


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_loosening_cloud_computer_import_contract_requires_an_adr(tmp_path: Path) -> None:
    old = """\
[tool.importlinter]
root_package = "cloud_computer"

[[tool.importlinter.contracts]]
name = "Only the browser driver imports browser-use"
type = "forbidden"
source_modules = ["cloud_computer"]
forbidden_modules = ["browser_use"]
ignore_imports = [
    "cloud_computer.browser -> browser_use",
]
"""
    new = old.replace(
        '"cloud_computer.browser -> browser_use",',
        '"cloud_computer.browser -> browser_use",\n    "cloud_computer.other -> browser_use",',
    )
    _write(tmp_path, CLOUD_PYPROJECT, new)
    found = problems(
        tmp_path,
        lambda p: old if p == CLOUD_PYPROJECT else "",
        {CLOUD_PYPROJECT},
        {CLOUD_PYPROJECT: [(11, '    "cloud_computer.other -> browser_use",')]},
        frozenset(),
    )
    assert len(found) == 1
    assert CLOUD_PYPROJECT in found[0]
    assert "Only the browser driver imports browser-use" in found[0]

    adr = "docs/adr/2026-12-08-browser-driver.md"
    _write(tmp_path, adr, "# Browser driver\n")
    with_adr = new.replace(
        '"cloud_computer.other -> browser_use",',
        f'"cloud_computer.other -> browser_use", # {adr}',
    )
    _write(tmp_path, CLOUD_PYPROJECT, with_adr)
    assert (
        problems(
            tmp_path,
            lambda p: old if p == CLOUD_PYPROJECT else "",
            {CLOUD_PYPROJECT},
            {CLOUD_PYPROJECT: [(11, f'    "cloud_computer.other -> browser_use", # {adr}')]},
            frozenset({adr}),
        )
        == []
    )


def test_adding_a_rule_to_desktop_left_off_requires_an_adr(tmp_path: Path) -> None:
    old = 'export const LEFT_OFF = {\n  "bun/format": "written the other way",\n};\n'
    new = (
        'export const LEFT_OFF = {\n  "bun/format": "written the other way",\n'
        '  "import/no-cycle": "cycles",\n};\n'
    )
    _write(tmp_path, DESKTOP_LEFT_OFF, new)
    found = problems(
        tmp_path,
        lambda p: old if p == DESKTOP_LEFT_OFF else "",
        {DESKTOP_LEFT_OFF},
        {DESKTOP_LEFT_OFF: [(3, '  "import/no-cycle": "cycles",')]},
        frozenset(),
    )
    assert len(found) == 1
    assert DESKTOP_LEFT_OFF in found[0]
    assert "import/no-cycle" in found[0]

    # Removing a rule (tightening) needs no ADR.
    _write(tmp_path, DESKTOP_LEFT_OFF, old)
    assert (
        problems(
            tmp_path,
            lambda p: new if p == DESKTOP_LEFT_OFF else "",
            {DESKTOP_LEFT_OFF},
            {},
            frozenset(),
        )
        == []
    )


def test_adding_a_file_to_desktop_reads_again_requires_an_adr(tmp_path: Path) -> None:
    old = 'const READS_AGAIN = {\n  "src/renderer/api/a.ts": "polls",\n};\n'
    new = (
        'const READS_AGAIN = {\n  "src/renderer/api/a.ts": "polls",\n'
        '  "src/renderer/api/b.ts": "also polls",\n};\n'
    )
    _write(tmp_path, DESKTOP_LINT_CONFIG, new)
    found = problems(
        tmp_path,
        lambda p: old if p == DESKTOP_LINT_CONFIG else "",
        {DESKTOP_LINT_CONFIG},
        {DESKTOP_LINT_CONFIG: [(3, '  "src/renderer/api/b.ts": "also polls",')]},
        frozenset(),
    )
    assert len(found) == 1
    assert "src/renderer/api/b.ts" in found[0]

    adr = "docs/adr/2026-12-08-polling-b.md"
    _write(tmp_path, adr, "# Polling b\n")
    with_adr = (
        'const READS_AGAIN = {\n  "src/renderer/api/a.ts": "polls",\n'
        f"  // {adr}\n"
        '  "src/renderer/api/b.ts": "also polls",\n};\n'
    )
    _write(tmp_path, DESKTOP_LINT_CONFIG, with_adr)
    assert (
        problems(
            tmp_path,
            lambda p: old if p == DESKTOP_LINT_CONFIG else "",
            {DESKTOP_LINT_CONFIG},
            {
                DESKTOP_LINT_CONFIG: [
                    (3, f"  // {adr}"),
                    (4, '  "src/renderer/api/b.ts": "also polls",'),
                ]
            },
            frozenset({adr}),
        )
        == []
    )


def test_loosening_desktop_import_boundaries_requires_an_adr(tmp_path: Path) -> None:
    old = (
        "// generated\n"
        '{"overrides": [{"files": ["src/shared/**/*.ts"], "rules": {"no-restricted-imports": '
        '["error", {"patterns": [{"regex": "^(?:\\\\.\\\\./)+main(?:/|$)", '
        '"message": "no main"}]}]}}]}\n'
    )
    loosened = (
        "// generated\n"
        '{"overrides": [{"files": ["src/shared/**/*.ts"], "rules": {"no-restricted-imports": '
        '["error", {"patterns": []}]}}]}\n'
    )
    _write(tmp_path, DESKTOP_OXLINTRC, loosened)
    found = problems(
        tmp_path,
        lambda p: old if p == DESKTOP_OXLINTRC else "",
        {DESKTOP_OXLINTRC},
        {},
        frozenset(),
    )
    assert len(found) == 1
    assert DESKTOP_OXLINTRC in found[0]
    assert "src/shared/**/*.ts" in found[0]

    tighter = (
        "// generated\n"
        '{"overrides": [{"files": ["src/shared/**/*.ts"], "rules": {"no-restricted-imports": '
        '["error", {"patterns": [{"regex": "^(?:\\\\.\\\\./)+main(?:/|$)", "message": "no main"}, '
        '{"regex": "^(?:\\\\.\\\\./)+renderer(?:/|$)", "message": "no renderer"}]}]}}]}\n'
    )
    _write(tmp_path, DESKTOP_OXLINTRC, tighter)
    assert (
        problems(
            tmp_path,
            lambda p: old if p == DESKTOP_OXLINTRC else "",
            {DESKTOP_OXLINTRC},
            {},
            frozenset(),
        )
        == []
    )
