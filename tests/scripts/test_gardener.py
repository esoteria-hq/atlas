from pathlib import Path

from gardener import collect, format_markdown


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_gardener_collects_debt_baselines_and_formats_markdown(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "desktop/page-effects.json",
        '{"about": "effects", "files": {"src/renderer/app/a.tsx": 5, "src/renderer/app/b.tsx": 2}}',
    )
    _write(
        tmp_path,
        "scripts/check_background_tasks.py",
        'EXCEPTIONS = {("atlas/a.py", "go"): (3, "why"), ("atlas/b.py", "run"): (1, "why")}\n',
    )
    _write(
        tmp_path,
        "desktop/lint/left-off.mjs",
        'export const LEFT_OFF = {\n  "a/b": "correctness: 2 findings to fix first",\n'
        '  "c/d": "style: written the other way",\n};\n',
    )
    _write(
        tmp_path,
        "desktop/lint/config.mjs",
        'const READS_AGAIN = {\n  "src/renderer/api/a.ts": "polls",\n};\n',
    )
    _write(
        tmp_path,
        "atlas/mod.py",
        "from typing import Any, cast\nX: Any = cast(int, 1)  # noqa: E501 - ok\n",
    )
    _write(tmp_path, "tests/test_mod.py", "import atlas.mod\n")

    report = collect(tmp_path)
    assert report.page_effects_total == 7
    assert report.page_effects_files == 2
    assert report.page_effects_top[0] == ("src/renderer/app/a.tsx", 5)
    assert report.ownerless_task_starts == 4
    assert report.desktop_left_off_fixable == ["a/b"]
    assert report.desktop_reads_again == 1
    assert report.atlas_any_count == 2
    assert report.atlas_cast_count == 1
    assert report.atlas_noqa_count == 1
    assert report.dead_python_modules == []

    md = format_markdown(report)
    assert "Weekly Gardener report" in md
    assert "`src/renderer/app/a.tsx` (5 effects)" in md
    assert "`a/b`" in md
