"""The fixtures every process that runs tests loads (`tests/conftest.py` loads them)."""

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

import httpx
import pytest
import yaml

from atlas import (
    config_profile,
    credential_values,
    file_locks,
    files_computer,
    local_embeddings,
    local_models,
    ocr_models,
    paths,
)
from atlas.api import (
    engine_work,
    first_discovery,
    github_routines,
    linear_events,
    rolodex_overviews,
    source_observers,
    task_recovery,
)
from atlas.approvals import onepassword_leases
from atlas.harness import plan_updates, sent_pictures
from atlas.integrations import cloud_embeddings, instantly, search_providers
from atlas.store import db
from atlas.store.db import MIGRATIONS, connect
from atlas.tools import moving_in
from atlas.tools import onepassword_broker as onepassword_tool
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
    digest = hashlib.sha256(Path(db.__file__).read_bytes())
    for path in sorted(MIGRATIONS.iterdir()):
        if path.is_file():
            digest.update(path.name.encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()[:16]


@pytest.fixture
def database_in_memory(migrated_database: Path) -> Iterator[sqlite3.Connection]:
    """A database in memory with every migration applied, foreign keys enforced, for a test of
    code given a connection: a copy of `migrated_database`."""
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
    marked `no_database`."""
    home = tmp_path / "atlas-home"
    monkeypatch.setenv("ATLAS_HOME", str(home))
    monkeypatch.setattr(config_profile, "_served_as", None)
    search_providers.clear_caches()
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
    written = shipped.stat()
    os.utime(template, ns=(written.st_atime_ns, written.st_mtime_ns))
    return shipped, template


@pytest.fixture(autouse=True)
def shipped_models(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suite_models_template: tuple[Path, Path]
) -> Path:
    """The shipped models.yaml's path."""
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
    """Tests get a notice at once; `tests/store/test_notification_limit.py` checks its two-minute
    settle."""
    from atlas.store import notifications

    monkeypatch.setattr(notifications, "SETTLE", 0.0)


@pytest.fixture(autouse=True)
def fresh_instantly_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test counts Instantly's limits afresh, as a new engine would."""
    monkeypatch.setattr(instantly, "_PACES", {})


@pytest.fixture(autouse=True)
def fresh_moves_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test's cloud computer is one the engine hasn't met, as after a restart."""
    monkeypatch.setattr(moving_in, "_moving", {})
    monkeypatch.setattr(moving_in, "_older_releases", dict[str, int]())


@pytest.fixture(autouse=True)
def nothing_asked_for_an_overview(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test starts with no Rolodex page's words asked about, as a new engine does: pytest cuts
    a test's folder name to 30 characters and gives a passing test's deleted folder to the next."""
    monkeypatch.setattr(rolodex_overviews, "_asked", set[tuple[str, str, str]]())
    monkeypatch.setattr(rolodex_overviews, "_failed_at", dict[tuple[str, str, str], float]())


@pytest.fixture(autouse=True)
def offline_plan_update_checks() -> Iterator[None]:
    """Keep CLI latest-version checks off the real network unless a test installs its own fake."""
    import httpx2

    class _NoNet(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            return httpx2.Response(404, request=request)

    plan_updates.use_http(_NoNet())
    yield
    plan_updates.use_http(None)


@pytest.fixture(autouse=True)
def files_on_a_mac(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test starts with a Mac's app answering for the files, as an engine does until its own
    Device attaches."""
    monkeypatch.setattr(files_computer, "_computers", files_computer.FilesComputers())


@pytest.fixture(autouse=True)
def no_kept_pictures(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test starts with no message pictures kept, as a new engine does."""
    monkeypatch.setattr(sent_pictures, "_kept", OrderedDict[str, Any]())


@pytest.fixture(autouse=True)
def no_speech_model_downloads(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test downloads the real speech runtime or models (hundreds of MB): an install with no
    `http` of the test's own is refused at once, as an engine with no connection is."""

    def refused(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("tests download no speech model", request=request)

    monkeypatch.setattr(
        local_models, "_network", lambda: httpx.AsyncClient(transport=httpx.MockTransport(refused))
    )


@pytest.fixture(autouse=True)
def no_ocr_model_downloads(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test downloads Tesseract language data from GitHub unless it provides its own client."""

    def refused(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("tests download no OCR model", request=request)

    monkeypatch.setattr(
        ocr_models, "_network", lambda: httpx.Client(transport=httpx.MockTransport(refused))
    )


@pytest.fixture(autouse=True)
def no_embedding_model_downloads(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test downloads the real local embedding ONNX weights (~110 MB) or calls OpenAI's real
    `/v1/embeddings` API: a call with no `http` of the test's own is refused at once."""

    def refused(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("tests make no live embedding network calls", request=request)

    monkeypatch.setattr(
        local_embeddings,
        "_network",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(refused)),
    )
    cloud_embeddings._clients.clear()  # pyright: ignore[reportPrivateUsage] - isolate loop client cache per test
    monkeypatch.setattr(
        cloud_embeddings,
        "_network",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(refused)),
    )


@pytest.fixture(autouse=True)
def fresh_onepassword_leases() -> Iterator[None]:
    """Each test starts and ends with no held 1Password brokered credential leases."""
    onepassword_leases.revoke_all()
    onepassword_tool.show_requests_with(None)
    yield
    onepassword_leases.revoke_all()
    onepassword_tool.show_requests_with(None)


@pytest.fixture(autouse=True)
def fresh_credential_values() -> None:
    """Each test starts knowing no credential values, as a new engine does."""
    forget_credential_values()


def forget_credential_values() -> None:
    """Forget every credential value the process has seen, as a new engine starts."""
    with credential_values._lock:  # pyright: ignore[reportPrivateUsage] - each test starts knowing no credential values, as a new engine does
        credential_values._recent.clear()  # pyright: ignore[reportPrivateUsage] - each test starts knowing no credential values, as a new engine does
        credential_values._generation = credential_values.generation() + 1  # pyright: ignore[reportPrivateUsage] - each test starts knowing no credential values, as a new engine does


@pytest.fixture(scope="session")
def skill_admissions(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Path:
    """One file of the bundled packages' scan results for every test process, kept between runs
    in pytest's cache."""
    cache: pytest.Cache | None = getattr(request.config, "cache", None)
    folder = cache.mkdir("skill-admissions") if cache else tmp_path_factory.getbasetemp().parent
    return folder / "skill-admissions.json"


@pytest.fixture(autouse=True)
def kept_skill_admissions(skill_admissions: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test process takes the bundled packages' scan results from the processes before it,
    as a new engine does."""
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


_loggers_at_start: tuple[dict[logging.Logger, _LoggerState], int] | None = None


def pytest_collection_finish(session: pytest.Session) -> None:
    global _loggers_at_start
    if _loggers_at_start is None:
        _loggers_at_start = _loggers_now()


@pytest.fixture(autouse=True)
def logging_levels_restored() -> Iterator[None]:
    """Each test ends with the loggers as the process had them before its first test, as a new
    engine starts: `uvicorn.Config` stops uvicorn's lines reaching the root, and
    `log_lines.configure` quiets the HTTP clients for the whole process."""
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
    """The engine's pass loops pass every 50 ms, not every half second, so a test's task never
    waits long for the next pass."""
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
    fake.fallback_reply("Nothing to decide.", when=is_coordinator_call)
    yield fake
    settle.close()
    holds.forget_parked()
    report_turns.forget()


def _review_continuation(body: dict[str, Any]) -> bool:
    frame = task_note(body).partition("[CURRENT TASK]\n")[2]
    try:
        state, _ = json.JSONDecoder().raw_decode(frame[frame.index("{") :])
        cards = json.loads(state["action_cards"])
        return bool(cards) and all(c["status"] not in {"pending", "sending"} for c in cards)
    except (ValueError, KeyError, TypeError):
        return False


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
