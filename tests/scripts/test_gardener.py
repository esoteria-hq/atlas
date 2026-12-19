import textwrap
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
    assert report.cloud_computer_noqa_count == 0
    assert report.cloud_computer_pyright_ignore_count == 0
    assert report.python_optional_bags == 0
    assert report.python_stringly_discriminators == 0
    assert report.dead_python_modules == []

    md = format_markdown(report)
    assert "Weekly Gardener report" in md
    assert "`src/renderer/app/a.tsx` (5 effects)" in md
    assert "`a/b`" in md


def test_gardener_collects_cloud_computer_suppressions_and_structural_debt(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "atlas/models.py",
        textwrap.dedent(
            """\
            from typing import Literal


            class CardBag:
                kind: Literal["email", "slack"]
                to: str | None = None
                subject: str | None = None
                channel: str | None = None


            class Event:
                kind: str
                status: str | None = None
            """
        ),
    )
    _write(
        tmp_path,
        "cloud_computer/cloud_computer/worker.py",
        textwrap.dedent(
            """\
            X = 1  # noqa: E501 - long line
            Y = 2  # noqa: BLE001 - broad catch
            Z = 3  # pyright: ignore[reportUnknownVariableType] - external


            class CloudBag:
                a: str | None = None
                b: str | None = None
                c: str | None = None
                d: str | None = None
                e: str | None = None


            class Runner:
                mode: str
            """
        ),
    )
    _write(tmp_path, "tests/test_models.py", "import atlas.models\n")

    report = collect(tmp_path)
    assert report.cloud_computer_noqa_count == 2
    assert report.cloud_computer_pyright_ignore_count == 1
    assert report.python_optional_bags == 2
    assert report.python_stringly_discriminators == 3

    md = format_markdown(report)
    assert "| `cloud_computer/` `# noqa:` suppressions | 2 |" in md
    assert "| `cloud_computer/` `# pyright: ignore[...]` suppressions | 1 |" in md
    assert "| Python optional-field bags (`structural_rules.py`) | 2 |" in md
    assert "| Python stringly-typed discriminators (`structural_rules.py`) | 3 |" in md
