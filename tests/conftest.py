"""The suite's run: which test files a shard runs, each file's time recorded, and the suite's
fixtures (`tests/suite_fixtures.py`, the fake providers among them) loaded in every process that
runs tests. This file imports no engine code: xdist's controller, which only hands tests to its
workers, loads it alone and starts them at once, instead of importing the whole engine first."""

import fcntl
import json
from pathlib import Path

import pytest
from shard_parts import deal, recorded, test_files

# The fixtures every test sees, from every test directory: every test's throwaway ATLAS_HOME, the
# fake OpenAI, and the fake providers.
SUITE_PLUGINS = ("tests.suite_fixtures", "tests.fakes.provider_fixtures")


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--shard",
        default="1/1",
        help="i/n: run only the i-th of n parts of the test files, parts of about equal time (CI "
        "runs them side by side)",
    )
    parser.addoption(
        "--record-durations",
        action="store_true",
        help="write each test file's time in this run into tests/durations.json, which --shard "
        "deals files by",
    )


# Seconds each test file took in the run that last recorded it (`--record-durations`; CI's shards
# keep theirs for scripts/durations_from_ci.py): --shard deals files by them.
DURATIONS = Path(__file__).parent / "durations.json"


def pytest_configure(config: pytest.Config) -> None:
    shard = str(config.getoption("shard"))
    index, _, count = shard.partition("/")
    if not (index.isdigit() and count.isdigit() and 1 <= int(index) <= int(count)):
        raise pytest.UsageError(f"--shard takes i/n with 1 <= i <= n, not {shard!r}")
    if int(count) > 1:
        config.stash[_SHARD_FILES] = shard_files(Path(__file__).parent, int(index) - 1, int(count))
    if not _hands_out_tests(config):
        for plugin in SUITE_PLUGINS:
            config.pluginmanager.import_plugin(plugin)


def _hands_out_tests(config: pytest.Config) -> bool:
    """Whether this is xdist's controller, which runs no test itself: what xdist starts its
    workers for (`--dist` set by `-n`, not only collecting), in the process that isn't one."""
    return (
        not hasattr(config, "workerinput")
        and config.getoption("dist", "no") != "no"
        and not config.getoption("collectonly")
    )


_SHARD_FILES = pytest.StashKey[frozenset[Path]]()


def shard_files(tests: Path, part: int, parts: int) -> frozenset[Path]:
    """The test files of part `part` of `parts`, dealt by their recorded times as
    `scripts/shard_parts.py` deals them. Only a part's own files are collected, so no process
    imports and collects the whole suite to run a part of it."""
    dealt = deal(test_files(tests), recorded(), parts)[part]
    return frozenset(tests.parent / name for name in dealt)


def pytest_ignore_collect(collection_path: Path, config: pytest.Config) -> bool | None:
    files = config.stash.get(_SHARD_FILES, None)
    if (
        files is not None
        and collection_path.suffix == ".py"
        and collection_path.name.startswith("test_")
        and collection_path not in files
    ):
        return True
    return None


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """A test file named on the command line is collected whatever its part: kept only in its
    own."""
    files = config.stash.get(_SHARD_FILES, None)
    if files is not None:
        config.hook.pytest_deselected(items=[item for item in items if item.path not in files])
        items[:] = [item for item in items if item.path in files]


# Each test file's seconds in this run; with xdist, the controlling process hears every report.
_seconds: dict[str, float] = {}


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    name = report.nodeid.partition("::")[0]
    _seconds[name] = _seconds.get(name, 0.0) + report.duration


def pytest_sessionfinish(session: pytest.Session) -> None:
    config = session.config
    if config.getoption("record_durations") and not hasattr(config, "workerinput"):
        # Locked: a shard's processes each add their own files' times as they end.
        with DURATIONS.open("a+") as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            file.seek(0)
            kept: dict[str, float] = json.loads(file.read() or "{}")
            kept.update({name: round(total, 2) for name, total in _seconds.items()})
            file.seek(0)
            file.truncate()
            file.write(json.dumps(dict(sorted(kept.items())), indent=0) + "\n")
