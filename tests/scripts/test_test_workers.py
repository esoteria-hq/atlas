"""`scripts/test.sh` runs files whose recorded times add up in several processes, and leaves a run
that is short, or that says how it wants to run, in one."""

from pathlib import Path

import pytest
import test_workers
from test_workers import MOST, workers

KNOWN = {"tests/api/test_slow.py": 60.0, "tests/api/test_mid.py": 8.0, "tests/test_quick.py": 0.4}


def asked(*argv: str, cores: int = 32) -> int:
    return workers(argv, KNOWN, cores)


def test_a_long_run_is_split_and_a_short_one_is_not() -> None:
    assert asked("tests/api/test_slow.py", "-q") == MOST
    assert asked("tests/api/test_mid.py") > 1
    assert asked("tests/test_quick.py", "-q") == 1


def test_a_file_with_no_recorded_time_never_splits_a_run() -> None:
    assert asked("tests/api/test_new.py") == 1


def test_a_small_machine_gets_fewer_processes() -> None:
    assert asked("tests/api/test_slow.py", cores=6) == 3
    assert asked("tests/api/test_slow.py", cores=1) == 1


@pytest.mark.parametrize(
    "option",
    [
        "-n0",
        "-n4",
        "--numprocesses=2",
        "-s",
        "-qs",
        "-sv",
        "--pdb",
        "--shard=1/8",
        "--record-durations",
        "--co",
    ],
)
def test_a_run_that_says_how_it_runs_stays_as_asked(option: str) -> None:
    assert asked("tests/api/test_slow.py", option) == 1


def test_a_run_that_picks_tests_stays_in_one_process() -> None:
    assert asked("tests/api/test_slow.py::test_one") == 1
    assert asked("tests/api/test_slow.py", "-k", "one") == 1
    assert asked("tests/api/test_slow.py", "-n", "0") == 1
    assert asked("tests/api/test_slow.py", "-n", "4") == 1


def test_an_outside_folder_option_value_does_not_crash_or_stop_splitting(tmp_path: Path) -> None:
    assert asked("tests/api/test_slow.py", "--basetemp", str(tmp_path)) == MOST


def test_plugins_turned_off_leave_a_run_split_unless_the_plugin_is_what_splits_it() -> None:
    assert asked("tests/api/test_slow.py", "-p", "no:cacheprovider") == MOST
    assert asked("tests/api/test_slow.py", "-p", "no:xdist") == 1


def test_a_part_of_a_dealt_run_starts_no_processes_of_its_own(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ATLAS_TEST_SHARD_DIR", "/tmp/shard")

    assert test_workers.main(["tests/api"]) == 0
    assert capsys.readouterr().out == "1\n"


def test_a_folder_counts_the_files_under_it() -> None:
    known = dict.fromkeys(test_workers.test_files(test_workers.ROOT / "tests"), 1.0)

    assert test_workers.seconds(["tests/scripts"], known) > 50
    assert test_workers.seconds(["tests/scripts/"], known) < sum(known.values())
