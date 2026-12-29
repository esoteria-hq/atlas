"""The suite's run: which test files a shard runs, each file's time recorded, and the suite's
fixtures loaded in every process."""

from pathlib import Path

import pytest

# No engine import here: xdist's controller loads this file alone and starts workers at once.
from shard_parts import deal_shards, record, recorded, test_files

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
    parser.addoption(
        "--verify-test-files",
        action="store_true",
        help="fail if any test file assigned to this process produced no test results",
    )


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
    return (
        not hasattr(config, "workerinput")
        and config.getoption("dist", "no") != "no"
        and not config.getoption("collectonly")
    )


_SHARD_FILES = pytest.StashKey[frozenset[Path]]()


def shard_files(tests: Path, part: int, parts: int) -> frozenset[Path]:
    """The test files of part `part` of `parts`, dealt by their recorded times as
    `scripts/shard_parts.py` deals them."""
    dealt, _ = deal_shards(test_files(tests), recorded(), parts, root=tests.parent)
    return frozenset(tests.parent / name for name in dealt[part])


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


_seconds: dict[str, float] = {}


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    name = report.nodeid.partition("::")[0]
    _seconds[name] = _seconds.get(name, 0.0) + report.duration


def pytest_sessionfinish(session: pytest.Session) -> None:
    config = session.config
    if config.getoption("record_durations") and not hasattr(config, "workerinput"):
        record(_seconds)
    if not config.getoption("verify_test_files") or session.exitstatus not in (
        pytest.ExitCode.OK,
        pytest.ExitCode.NO_TESTS_COLLECTED,
    ):
        return
    assigned = {Path(arg).resolve().relative_to(config.rootpath).as_posix() for arg in config.args}
    if missing := sorted(assigned.difference(_seconds)):
        for path in missing:
            print(f"No test results for assigned file: {path}")
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
    else:
        print(f"Recorded test results for all {len(assigned)} assigned files")
