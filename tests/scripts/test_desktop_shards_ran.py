"""CI's desktop test shards together ran every test file the desktop's runner covers, each once."""

import subprocess
import sys
from pathlib import Path

from desktop_shards_ran import covered, problems, ran

REPO = Path(__file__).resolve().parents[2]


def junit(folder: Path, group: str, *files: str) -> None:
    """A shard's JUnit for `group`: a top-level suite a file, each with a describe nested in it."""
    folder.mkdir(parents=True, exist_ok=True)
    case = '<testcase name="t" time="0.1"/>'
    suites = "".join(
        f'<testsuite name="{f}" file="{f}" tests="1">'
        f'<testsuite name="a describe" file="{f}" tests="1">{case}</testsuite>'
        "</testsuite>"
        for f in files
    )
    (folder / f"{group}.xml").write_text(f"<testsuites>{suites}</testsuites>")


def test_the_runner_lists_its_test_files_and_none_of_their_helpers() -> None:
    files = covered()

    assert "tests/attempt.test.ts" in files
    assert "tests/renderer/access.test.tsx" in files
    assert "tests/renders/window.renders.tsx" in files
    assert "tests/renderer/fake-engine.ts" not in files
    assert len(files) == len(set(files))


def test_shards_that_ran_each_file_once_pass(tmp_path: Path) -> None:
    junit(tmp_path / "desktop-test-results-1", "node", "tests/a.test.ts")
    junit(tmp_path / "desktop-test-results-2", "dom", "tests/b.test.tsx")

    # A describe nested in a file is not the file run again.
    assert problems(["tests/a.test.ts", "tests/b.test.tsx"], ran(tmp_path)) == []


def test_a_file_no_shard_ran_twice_or_unknown_is_named(tmp_path: Path) -> None:
    junit(tmp_path / "desktop-test-results-1", "node", "tests/a.test.ts", "tests/c.test.ts")
    junit(tmp_path / "desktop-test-results-2", "node", "tests/a.test.ts")

    assert problems(["tests/a.test.ts", "tests/b.test.tsx"], ran(tmp_path)) == [
        "tests/b.test.tsx ran in no shard",
        "tests/a.test.ts ran 2 times",
        "tests/c.test.ts ran but isn't a test file the runner covers",
    ]


def test_the_check_fails_when_a_shard_left_files_out(tmp_path: Path) -> None:
    # Every file the runner covers but one, as a lost shard would leave them.
    every = covered()
    junit(tmp_path / "desktop-test-results-1", "node", *every[1:])

    done = subprocess.run(
        [sys.executable, "scripts/desktop_shards_ran.py", str(tmp_path)],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 1
    assert f"{every[0]} ran in no shard" in done.stdout


def test_the_check_passes_when_the_shards_ran_every_file(tmp_path: Path) -> None:
    every = covered()
    half = len(every) // 2
    junit(tmp_path / "desktop-test-results-1", "node", *every[:half])
    junit(tmp_path / "desktop-test-results-2", "dom", *every[half:])

    done = subprocess.run(
        [sys.executable, "scripts/desktop_shards_ran.py", str(tmp_path)],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0
    assert f"all {len(every)} test files ran, each once, across 2 shards" in done.stdout
