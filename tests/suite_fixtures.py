"""The fixtures every process that runs tests loads (`tests/conftest.py` loads them): each test's
throwaway ATLAS_HOME holding a copy of the run's migrated database, the shipped models with the
suite's model, the process's memories each test starts without, the engine's loops quickened, and
the fake OpenAI; plus the fake providers (`tests/fakes/provider_fixtures.py`)."""

import base64
import hashlib
import json
import logging
import os
import shutil
import sqlite3
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
import yaml

from atlas import credential_values, file_locks, files_computer, paths
from atlas.api import (
    engine_work,
    first_discovery,
    github_routines,
    linear_events,
    rolodex_overviews,
    source_observers,
    task_recovery,
)
from atlas.harness import sent_pictures
from atlas.integrations import instantly
from atlas.store import db
from atlas.store.db import MIGRATIONS, connect
from atlas.tools import moving_in
from tests.fakes import fake_cloud_computer_wire as held
from tests.fakes import holds, report_turns, runs_due
from tests.fakes.fake_openai import FakeOpenAI, task_note
from tests.fakes.reviewer import allowed
from tests.fakes.side_calls import (
    is_auto_review_call,
    is_coordinator_call,
    is_financial_call,
    is_side_call,
)


@pytest.fixture(scope="session")
def migrated_database(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The migrated database every test in this shard copies into its own profile."""
    run = tmp_path_factory.getbasetemp()
    if shared := os.environ.get("ATLAS_TEST_SHARD_DIR"):
        run = Path(shared)
    elif "PYTEST_XDIST_WORKER" in os.environ:
        run = run.parent
    built = run / f"migrated-{_migrations_key()}.db"
    with file_locks.held(run / "migrated.lock"):
        if not built.exists():
            making = run / f"migrating-{os.getpid()}"
            with pytest.MonkeyPatch.context() as monkeypatch:
                monkeypatch.setenv("ATLAS_HOME", str(making))
                # The last close folds the WAL into the file, so a copy is complete.
                connect().close()
                os.replace(paths.database(), built)
            shutil.rmtree(making)
    return built


def _migrations_key() -> str:
    """What the migrated database is made of: every migration file and the code applying them."""
    digest = hashlib.sha256(Path(db.__file__).read_bytes())
    for path in sorted(MIGRATIONS.iterdir()):
        if path.is_file():
            digest.update(path.name.encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()[:16]


@pytest.fixture
def database_in_memory(migrated_database: Path) -> Iterator[sqlite3.Connection]:
    """A database in memory with every migration applied, foreign keys enforced, for a test of
    code given a connection: a copy of `migrated_database`. Migrating one from empty takes a
    second and a half; copying takes a millisecond (`tests/store/test_db.py` holds the copy to
    what migrating builds)."""
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as memory:
        with closing(sqlite3.connect(migrated_database)) as migrated:
            migrated.backup(memory)
        memory.execute("PRAGMA foreign_keys=ON")
        yield memory


@pytest.fixture(autouse=True)
def cloud_computer_wire_held() -> Iterator[None]:
    """Every exchange with the pretend cloud computer is one the service could have
    (`tests.fakes.fake_cloud_computer_wire`); a test whose exchange isn't fails here."""
    held.PROBLEMS.clear()
    yield
    problems, held.PROBLEMS[:] = list(held.PROBLEMS), []
    assert not problems, "The pretend cloud computer left the service's wire:\n" + "\n".join(
        dict.fromkeys(problems)
    )


@pytest.fixture(autouse=True)
def isolated_home(
    request: pytest.FixtureRequest,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    migrated_database: Path,
) -> Path:
    """The test's own ATLAS_HOME, holding a copy of the migrated database unless the test is
    marked `no_database`. Migrating from empty takes half a second; copying takes a millisecond."""
    home = tmp_path / "atlas-home"
    monkeypatch.setenv("ATLAS_HOME", str(home))
    if "no_database" not in request.keywords:
        home.mkdir()
        shutil.copyfile(migrated_database, paths.database())
    return home


@pytest.fixture(autouse=True)
def profile_vault_key(monkeypatch: pytest.MonkeyPatch) -> str:
    """The profile's Vault key, which every installed Atlas has (`scripts/install.sh`) and which
    seals the credentials folder's files; a test of an Atlas without one deletes it."""
    key = base64.urlsafe_b64encode(bytes(range(32))).decode()
    monkeypatch.setenv("ATLAS_VAULT_KEY", key)
    return key


# The model the suite runs on, whichever the shipped models.yaml configures: the fake Responses API
# answers in OpenAI's shapes, and tests of another model's API name that model themselves.
SUITE_MODEL = "gpt-6-luna"


@pytest.fixture(scope="session")
def suite_models_template(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """The shipped model settings and the suite's default, serialized once per process."""
    shipped = paths.models_file()
    template = tmp_path_factory.mktemp("models") / "models.yaml"
    settings = yaml.safe_load(shipped.read_text())
    settings["llm"]["model"] = SUITE_MODEL
    template.write_text(yaml.safe_dump(settings))
    # The shipped settings start settled. A test's own write still gets a fresh timestamp.
    written = shipped.stat()
    os.utime(template, ns=(written.st_atime_ns, written.st_mtime_ns))
    return shipped, template


@pytest.fixture(autouse=True)
def shipped_models(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suite_models_template: tuple[Path, Path]
) -> Path:
    """The shipped models.yaml's path. Each test can edit its own copy of the suite's settings."""
    shipped, template = suite_models_template
    models = tmp_path / "models.yaml"
    shutil.copy2(template, models)
    monkeypatch.setattr(paths, "models_file", lambda: models)
    return shipped


@pytest.fixture
def roomy_window() -> None:
    """SUITE_MODEL with a context window whose 2% holds every bundled skill's line whole: at its
    shipped window the Skills section shortens descriptions to fit."""
    models = paths.models_file()
    settings = yaml.safe_load(models.read_text())
    settings["llm"]["request_budgets"][SUITE_MODEL] = 3_000_000
    models.write_text(yaml.safe_dump(settings))


@pytest.fixture(autouse=True)
def notices_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """A notice for a card Atlas brought unasked settles two minutes before a Device may show it
    (`notifications.SETTLE`); tests about what a notice says get it at once, and
    `tests/store/test_notification_limit.py` checks the settle itself."""
    from atlas.store import notifications

    monkeypatch.setattr(notifications, "SETTLE", 0.0)


@pytest.fixture(autouse=True)
def fresh_instantly_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test counts Instantly's limits afresh, as a new engine would: the process keeps one
    `Pace` per key, on the real clock, so tests sharing a key would otherwise wait on each other's
    reads (listing emails is 20 a minute)."""
    monkeypatch.setattr(instantly, "_PACES", {})


@pytest.fixture(autouse=True)
def fresh_moves_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test's cloud computer is one the engine hasn't met, as after a restart: the process
    remembers a cloud computer on the older release, and every test's has the same address."""
    monkeypatch.setattr(moving_in, "_moving", {})
    monkeypatch.setattr(moving_in, "_older_releases", dict[str, int]())


@pytest.fixture(autouse=True)
def nothing_asked_for_an_overview(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test starts with no Rolodex page's words asked about, as a new engine does: the
    process keeps them by Rolodex folder, and the cases of a parametrized test share one folder
    (pytest cuts a test's folder name to 30 characters, deletes a passing test's folder and gives
    its name to the next)."""
    monkeypatch.setattr(rolodex_overviews, "_asked", set[tuple[str, str, str]]())


@pytest.fixture(autouse=True)
def files_on_a_mac(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test starts with a Mac's app answering for the files, as an engine does until its own
    Device attaches (`files_computer`): the process keeps the platform it attached on."""
    monkeypatch.setattr(files_computer, "_computers", files_computer.FilesComputers())


@pytest.fixture(autouse=True)
def no_kept_pictures(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test starts with no message pictures kept, as a new engine does: the process keeps
    them by session id, and tests reuse session ids."""
    monkeypatch.setattr(sent_pictures, "_kept", OrderedDict[str, Any]())


@pytest.fixture(autouse=True)
def fresh_credential_values() -> None:
    """Each test starts knowing no credential values, as a new engine does: the process keeps
    every value it has seen, so a worker's later tests masked text against the tokens of every
    test before them."""
    forget_credential_values()


def forget_credential_values() -> None:
    """Forget every credential value the process has seen, as a new engine starts."""
    # A new generation, too: caches of masked text are kept by generation.
    with credential_values._lock:  # pyright: ignore[reportPrivateUsage] - each test starts knowing no credential values, as a new engine does
        credential_values._recent.clear()  # pyright: ignore[reportPrivateUsage] - each test starts knowing no credential values, as a new engine does
        credential_values._generation = credential_values.generation() + 1  # pyright: ignore[reportPrivateUsage] - each test starts knowing no credential values, as a new engine does


@pytest.fixture(scope="session")
def skill_admissions(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Path:
    """One file of the bundled packages' scan results for every test process, kept between runs in
    pytest's cache (CI restores it); in the run's temporary folder with the cache switched off."""
    cache: pytest.Cache | None = getattr(request.config, "cache", None)
    folder = cache.mkdir("skill-admissions") if cache else tmp_path_factory.getbasetemp().parent
    return folder / "skill-admissions.json"


@pytest.fixture(autouse=True)
def kept_skill_admissions(skill_admissions: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test process takes the bundled packages' scan results from the processes before it, as
    a new engine does from the last: each test's home is new, and scanning the bundled tree took
    ten seconds of CPU a worker."""
    monkeypatch.setattr(paths, "skill_admissions_file", lambda: skill_admissions)


type _LoggerState = tuple[int, bool, list[logging.Handler], bool]

_NEW_LOGGER: _LoggerState = (logging.NOTSET, True, [], False)


def _loggers() -> list[logging.Logger]:
    manager = logging.Logger.manager
    return [
        logger
        for logger in (logging.getLogger(), *manager.loggerDict.values())
        if isinstance(logger, logging.Logger)
    ]


def _loggers_now() -> tuple[dict[logging.Logger, _LoggerState], int]:
    loggers = {
        logger: (logger.level, logger.propagate, list(logger.handlers), logger.disabled)
        for logger in _loggers()
    }
    return loggers, logging.Logger.manager.disable


# The loggers as the process had them before its first test: each test's fixtures, a module's or
# a session's included, begin after this. Taken once, so a pytester run inside a test keeps the
# process's.
_loggers_at_start: tuple[dict[logging.Logger, _LoggerState], int] | None = None


def pytest_collection_finish(session: pytest.Session) -> None:
    global _loggers_at_start
    if _loggers_at_start is None:
        _loggers_at_start = _loggers_now()


@pytest.fixture(autouse=True)
def logging_levels_restored() -> Iterator[None]:
    """Each test ends with the loggers as the process had them before its first test, as a new
    engine starts: each one's level, whether it passes lines up, its handlers and whether it is
    off, and a logger made since as a new one is. `log_lines.configure` quiets the HTTP clients
    for the whole process, so a worker's later tests missed the request lines httpx logs (and a
    test that no key is logged passed on nothing); `uvicorn.Config` stops uvicorn's lines reaching
    the root, so a later test never heard `uvicorn.error` (CI run 44954545794). Not the loggers as
    each test began: a module-scoped fixture sets uvicorn up before then, and the files after the
    gateway's servers heard nothing (CI run 44956026713)."""
    loggers, off = _loggers_at_start or _loggers_now()
    yield
    logging.disable(off)
    root = logging.getLogger()
    for logger in _loggers():
        level, propagate, handlers, disabled = loggers.get(logger, _NEW_LOGGER)
        logger.setLevel(level)
        if logger is not root:  # pytest's own capture handlers come and go on the root
            logger.propagate, logger.handlers[:], logger.disabled = propagate, handlers, disabled


@pytest.fixture(autouse=True)
def quick_recovery_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    """The engine's pass loop passes every 50 ms, not every half second: each task a test
    starts would otherwise wait for the next pass, and that waiting was most of the suite's time.
    So do the loops that carry an app's change to its Wake-up or routine (reading it, admitting
    it, Linear's and GitHub's deliveries, first mail discovery): each change a test makes waited
    out a tick of each, half a second to a second, and a proactive case spent most of its time
    asleep. The cloud computer's upkeep passes every half second, not every ten."""
    monkeypatch.setattr(engine_work, "PASS_EVERY", 0.05)
    for loop in (source_observers, linear_events, github_routines, first_discovery):
        monkeypatch.setattr(loop, "LOOK_EVERY", 0.05)
    monkeypatch.setattr(task_recovery, "UPKEEP_EVERY", 0.5)


@pytest.fixture
def fake_openai(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeOpenAI]:
    """The fake OpenAI. Side calls (titles) get only replies routed to them, so a test that
    scripts its runs' replies never has one taken by a title call, and they are recorded in
    `side_requests`, out of `requests`. Financial collaborators have their own isolated script
    lane and `isolated_requests` records, independent of ordinary collaborator assertions. Auto
    Review allows every action a test doesn't script a verdict for (`tests/fakes/reviewer.py`).
    A reply scripted while an engine runs waits for the runs already due to call the model
    (`tests/fakes/runs_due.py`), so none of them takes it; a hold the test left unreleased is
    forgotten as it ends. A test that waits for a report turn only a slow Subagent brings fails,
    saying how to hold the Subagent's answer (`tests/fakes/report_turns.py`)."""
    fake = FakeOpenAI(
        side_calls=is_side_call, isolated_calls=is_financial_call, reserved=is_auto_review_call
    )
    fake.settle = settle = runs_due.Settle(monkeypatch)
    report_turns.watch(monkeypatch)
    fake.fallback_reply("Reviewed action complete.", when=_review_continuation)
    fake.fallback_reply(allowed(), when=is_auto_review_call)
    # The Coordinator decides nothing a test doesn't script, so every report shows as drafted.
    fake.fallback_reply("Nothing to decide.", when=is_coordinator_call)
    yield fake
    settle.close()
    holds.forget_parked()
    report_turns.forget()


def _review_continuation(body: dict[str, Any]) -> bool:
    frame = task_note(body).partition("[CURRENT TASK]\n")[2]
    try:
        # The state is the note's first JSON; reference context may follow it.
        state, _ = json.JSONDecoder().raw_decode(frame[frame.index("{") :])
        cards = json.loads(state["action_cards"])
        return bool(cards) and all(c["status"] not in {"pending", "sending"} for c in cards)
    except (ValueError, KeyError, TypeError):
        return False


@pytest.fixture
def anyio_backend() -> str:
    # Async tests (`pytest.mark.anyio`) run on asyncio only: the engine and the fake use asyncio.
    return "asyncio"
