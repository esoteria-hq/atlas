"""The engine's test files run as one process per core, each given only its part of them."""

import subprocess
import sys
from pathlib import Path

import pytest
import shard_parts

pytest_plugins = ["pytester"]


def test_every_test_file_runs_in_exactly_one_part_of_one_shard() -> None:
    every = shard_parts.test_files(shard_parts.ROOT / "tests")
    known = shard_parts.recorded()
    ran = [
        name
        for shard in range(1, 9)
        for part in shard_parts.plan([f"--shard={shard}/8", "-q"], 8, known)[0]
        for name in part
    ]

    assert sorted(ran) == every


def test_a_process_held_to_some_cores_starts_a_part_for_each_of_those_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def slot(_pid: int) -> set[int]:
        return set(range(12))

    monkeypatch.setattr(shard_parts.os, "cpu_count", lambda: 96)
    monkeypatch.setattr(shard_parts.os, "sched_getaffinity", slot, raising=False)

    assert shard_parts.cores() == 12


def test_workers_caps_local_runs_and_preserves_full_slot_on_ci(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shard_parts, "cores", lambda: 32)
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("ATLAS_TEST_WORKERS", raising=False)
    assert shard_parts.workers() == shard_parts.LOCAL_MAX_WORKERS

    monkeypatch.setenv("ATLAS_TEST_WORKERS", "12")
    assert shard_parts.workers() == 12

    monkeypatch.delenv("ATLAS_TEST_WORKERS", raising=False)
    monkeypatch.setenv("CI", "true")
    assert shard_parts.workers() == 32


def test_each_part_names_its_files_in_path_order_so_each_folder_is_visited_once() -> None:
    parts, _ = shard_parts.plan(["--shard=1/8"], 8, shard_parts.recorded())

    assert all(part == sorted(part) for part in parts)


RECORDS = (
    sys.executable,
    "-c",
    "import pathlib, sys, shard_parts\n"
    "shard_parts.DURATIONS = pathlib.Path(sys.argv[1])\n"
    "for n in range(int(sys.argv[3])):\n"
    "    shard_parts.record({f'tests/{sys.argv[2]}_{n}.py': 1.0})",
)


def recording(durations: Path, who: str, times: int) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        [*RECORDS, str(durations), who, str(times)], cwd=shard_parts.ROOT / "scripts"
    )


@pytest.fixture
def durations(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "durations.json"
    monkeypatch.setattr(shard_parts, "DURATIONS", path)
    shard_parts.record({f"tests/test_{n}.py": 1.0 for n in range(1500)})
    return path


def test_the_times_read_while_another_process_records_its_own_are_never_empty_or_half_written(
    durations: Path,
) -> None:
    writer = recording(durations, "a", 100)

    seen: list[int] = []
    while writer.poll() is None:
        seen.append(len(shard_parts.recorded()))

    assert writer.returncode == 0
    assert seen and min(seen) >= 1500


def test_processes_recording_at_once_each_keep_every_time_they_recorded(durations: Path) -> None:
    writers = [recording(durations, who, 50) for who in ("a", "b", "c")]

    assert [writer.wait() for writer in writers] == [0, 0, 0]
    kept = shard_parts.recorded()
    assert {f"tests/{who}_{n}.py" for who in "abc" for n in range(50)} <= kept.keys()


def test_named_files_are_dealt_alone_and_the_options_go_to_every_part() -> None:
    named = ["tests/test_a.py", "tests/test_b.py", "tests/test_c.py"]

    parts, options = shard_parts.plan([*named, "-q", "--maxfail=7"], 8, {})

    assert sorted(name for part in parts for name in part) == named
    assert len(parts) == 3
    assert options == ["-q", "--maxfail=7"]


def test_the_slowest_files_go_first_each_to_the_lightest_part() -> None:
    known = {"a": 10.0, "b": 6.0, "c": 5.0, "d": 4.0, "e": 1.0}

    dealt = shard_parts.deal(list(known), known, 2)

    assert dealt == [["a", "d"], ["b", "c", "e"]]


def test_a_file_with_no_recorded_time_counts_as_a_middling_one() -> None:
    known = {"a": 9.0, "b": 5.0, "c": 1.0}

    dealt = shard_parts.deal(["a", "b", "c", "new"], known, 2)

    assert dealt == [["a", "c"], ["b", "new"]]


FAKE = (sys.executable, "-c", "import sys; print('ran', *sys.argv[1:]); sys.exit(int(sys.argv[1]))")


def test_each_parts_lines_come_after_its_number_and_the_run_passes_when_every_part_did(
    capsys: pytest.CaptureFixture[str],
) -> None:
    passed = shard_parts.run([["0"], [str(shard_parts.NO_TESTS)]], ["-q"], FAKE)

    said = capsys.readouterr().out
    assert passed
    assert "[1] ran 0 -q" in said and "[2] ran 5 -q" in said
    assert "== part 2: 1 files, passed" in said


def test_the_run_fails_when_any_part_fails(capsys: pytest.CaptureFixture[str]) -> None:
    passed = shard_parts.run([["0"], ["1"]], [], FAKE)

    assert not passed
    assert "== part 2: 1 files, failed (1)" in capsys.readouterr().out


def test_a_merge_group_worker_fails_when_an_assigned_file_has_no_results(
    pytester: pytest.Pytester,
) -> None:
    pytester.makepyfile(
        test_covered="def test_covered(): pass",
        test_missing='"This file produced no test results."',
    )

    run = pytester.runpytest_inprocess(
        "-p", "tests.conftest", "--verify-test-files", "test_covered.py", "test_missing.py", "-q"
    )

    run.assert_outcomes(passed=1)
    assert run.ret == pytest.ExitCode.TESTS_FAILED
    run.stdout.fnmatch_lines(["*No test results for assigned file: test_missing.py*"])


def test_parts_copy_the_same_migrated_database(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts: list[list[str]] = []
    for name in ("first", "second"):
        test = tmp_path / f"test_{name}.py"
        test.write_text(
            "from atlas import paths\n"
            "def test_profile(migrated_database):\n"
            "    assert paths.database().read_bytes() == migrated_database.read_bytes()\n"
            "    print(f'snapshot: {migrated_database}')\n"
            "    print(f'profile: {paths.database()}')\n"
        )
        parts.append([str(test), f"--basetemp={tmp_path / name}"])

    pytest_command = (
        sys.executable,
        "-m",
        "pytest",
        "-c",
        "pyproject.toml",
        "-p",
        "tests.suite_fixtures",
    )
    assert shard_parts.run(parts, ["-qs"], pytest_command)

    lines = capsys.readouterr().out.splitlines()
    snapshots = [line.partition("snapshot: ")[2] for line in lines if "snapshot: " in line]
    profiles = [line.partition("profile: ")[2] for line in lines if "profile: " in line]
    assert len(snapshots) == 2 and snapshots[0] == snapshots[1]
    assert len(profiles) == 2 and profiles[0] != profiles[1]


def test_parallel_pytest_parts_own_their_temporary_directories(
    pytester: pytest.Pytester, capsys: pytest.CaptureFixture[str]
) -> None:
    fixture = pytester.makepyfile(
        """
        import os
        from pathlib import Path

        def test_temporary_directory(tmp_path_factory):
            base = tmp_path_factory.getbasetemp()
            assert base.parent == Path(os.environ["ATLAS_TEST_SHARD_DIR"]).resolve()
            print(f"base: {base}")
        """
    )
    config = pytester.makeini("[pytest]")
    command = (sys.executable, "-m", "pytest", "-c", str(config), "--disable-plugin-autoload")
    assert shard_parts.run([[str(fixture)], [str(fixture)]], ["-qs"], command)

    bases = [
        line.partition("base: ")[2]
        for line in capsys.readouterr().out.splitlines()
        if "base: " in line
    ]
    assert len(bases) == len(set(bases)) == 2


def test_deal_shards_pins_doc_tool_tests_and_handicaps_their_shards(tmp_path: Path) -> None:
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    doc_file = "tests/test_pdf_render.py"
    (tmp_path / doc_file).write_text("import subprocess\n# calls pdftoppm and libreoffice\n")
    plain_files = [f"tests/test_plain_{i}.py" for i in range(6)]
    for rel in plain_files:
        (tmp_path / rel).write_text("def test_ok():\n    assert 1 == 1\n")

    known = {doc_file: 50.0, **{rel: 50.0 for rel in plain_files}}
    shards, doc_shards = shard_parts.deal_shards([doc_file, *plain_files], known, 4, root=tmp_path)

    assert doc_shards == {0}
    assert sorted(name for shard in shards for name in shard) == sorted([doc_file, *plain_files])
    assert doc_file in shards[0]
    assert all(doc_file not in shards[i] for i in range(1, 4))
    assert sum(known[f] for f in shards[0]) < sum(known[f] for f in shards[1])
