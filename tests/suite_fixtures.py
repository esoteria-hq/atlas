"""The fixtures every process that runs tests loads (`tests/conftest.py` loads them)."""

from __future__ import annotations

import base64
import hashlib
import importlib.abc
import importlib.machinery
import importlib.util
import json
import logging
import os
import shutil
import sqlite3
import sys
from collections import OrderedDict
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing, suppress
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
import yaml

from atlas import config_profile, file_locks, paths
from atlas.store import db
from atlas.store.db import MIGRATIONS, connect

if TYPE_CHECKING:
    from tests.fakes.fake_openai import FakeOpenAI


class _PostImportPatchLoader(importlib.abc.Loader):
    """Wraps a module's loader so autouse monkeypatches apply immediately on first import."""

    def __init__(self, wrapped: importlib.abc.Loader, on_load: Callable[[Any], None]) -> None:
        self._wrapped = wrapped
        self._on_load = on_load

    def create_module(self, spec: importlib.machinery.ModuleSpec) -> Any:
        return self._wrapped.create_module(spec)

    def exec_module(self, module: Any) -> None:
        self._wrapped.exec_module(module)
        self._on_load(module)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._wrapped, name)


class _PostImportFinder(importlib.abc.MetaPathFinder):
    """Defers autouse fixture patches until a test actually imports the target module."""

    def __init__(self) -> None:
        self.hooks: dict[str, list[Callable[[Any], None]]] = {}
        self._finding: set[str] = set()

    def find_spec(
        self,
        fullname: str,
        path: Sequence[str] | None,
        target: Any = None,
    ) -> importlib.machinery.ModuleSpec | None:
        if fullname not in self.hooks or fullname in self._finding:
            return None
        self._finding.add(fullname)
        try:
            spec = importlib.util.find_spec(fullname)
        finally:
            self._finding.discard(fullname)
        if spec is None or spec.loader is None:
            return None

        def run_hooks(module: Any) -> None:
            for callback in list(self.hooks.get(fullname, ())):
                callback(module)

        spec.loader = _PostImportPatchLoader(spec.loader, run_hooks)
        return spec


_POST_IMPORT = _PostImportFinder()
sys.meta_path.insert(0, _POST_IMPORT)


def _loaded(name: str) -> Any | None:
    return sys.modules.get(name)


def _patch_when_loaded(module_name: str, apply: Callable[[Any], None]) -> Callable[[], None]:
    """Apply `apply(module)` now if `module_name` is loaded, else right after its first import.
    Returns an unregister callback for fixture teardown."""
    if (loaded := _loaded(module_name)) is not None:
        apply(loaded)
        return lambda: None
    callbacks = _POST_IMPORT.hooks.setdefault(module_name, [])
    callbacks.append(apply)

    def unregister() -> None:
        registered = _POST_IMPORT.hooks.get(module_name)
        if not registered:
            return
        with suppress(ValueError):
            registered.remove(apply)
        if not registered:
            _POST_IMPORT.hooks.pop(module_name, None)

    return unregister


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
    if (held := sys.modules.get("tests.fakes.fake_cloud_computer_wire")) is not None:
        held.PROBLEMS.clear()
    yield
    if (held := sys.modules.get("tests.fakes.fake_cloud_computer_wire")) is not None:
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
    if (search_providers := sys.modules.get("atlas.integrations.search_providers")) is not None:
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
def notices_at_once(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Tests get a notice at once; `tests/store/test_notification_limit.py` checks its two-minute
    settle."""
    unregister = _patch_when_loaded(
        "atlas.store.notifications",
        lambda notifications: monkeypatch.setattr(notifications, "SETTLE", 0.0),
    )
    try:
        yield
    finally:
        unregister()


@pytest.fixture(autouse=True)
def fresh_instantly_limits(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Each test counts Instantly's limits afresh, as a new engine would."""
    if (instantly := sys.modules.get("atlas.integrations.instantly")) is not None:
        monkeypatch.setattr(instantly, "_PACES", {})
    yield
    if (instantly := sys.modules.get("atlas.integrations.instantly")) is not None:
        instantly._PACES.clear()


@pytest.fixture(autouse=True)
def fresh_moves_in(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Each test's cloud computer is one the engine hasn't met, as after a restart."""
    if (moving_in := sys.modules.get("atlas.tools.moving_in")) is not None:
        monkeypatch.setattr(moving_in, "_moving", {})
        monkeypatch.setattr(moving_in, "_older_releases", dict[str, int]())
    yield
    if (moving_in := sys.modules.get("atlas.tools.moving_in")) is not None:
        moving_in._moving.clear()
        moving_in._older_releases.clear()


@pytest.fixture(autouse=True)
def nothing_asked_for_an_overview(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Each test starts with no Rolodex page's words asked about, as a new engine does: pytest cuts
    a test's folder name to 30 characters and gives a passing test's deleted folder to the next."""
    if (rolodex_overviews := sys.modules.get("atlas.api.rolodex_overviews")) is not None:
        monkeypatch.setattr(rolodex_overviews, "_asked", set[tuple[str, str, str]]())
        monkeypatch.setattr(rolodex_overviews, "_failed_at", dict[tuple[str, str, str], float]())
    yield
    if (rolodex_overviews := sys.modules.get("atlas.api.rolodex_overviews")) is not None:
        rolodex_overviews._asked.clear()
        rolodex_overviews._failed_at.clear()


@pytest.fixture(autouse=True)
def offline_plan_update_checks() -> Iterator[None]:
    """Keep CLI latest-version checks off the real network unless a test installs its own fake."""

    def install(plan_updates: Any) -> None:
        import httpx2

        class _NoNet(httpx2.AsyncBaseTransport):
            async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
                return httpx2.Response(404, request=request)

        plan_updates.use_http(_NoNet())

    unregister = _patch_when_loaded("atlas.harness.plan_updates", install)
    try:
        yield
    finally:
        unregister()
        if (plan_updates := sys.modules.get("atlas.harness.plan_updates")) is not None:
            plan_updates.use_http(None)


@pytest.fixture(autouse=True)
def files_on_a_mac(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Each test starts with a Mac's app answering for the files, as an engine does until its own
    Device attaches."""
    if (files_computer := _loaded("atlas.files_computer")) is not None:
        monkeypatch.setattr(files_computer, "_computers", files_computer.FilesComputers())
    yield
    if (files_computer := _loaded("atlas.files_computer")) is not None:
        files_computer._computers = files_computer.FilesComputers()


@pytest.fixture(autouse=True)
def no_kept_pictures(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Each test starts with no message pictures kept, as a new engine does."""
    if (sent_pictures := sys.modules.get("atlas.harness.sent_pictures")) is not None:
        monkeypatch.setattr(sent_pictures, "_kept", OrderedDict[str, Any]())
    yield
    if (sent_pictures := sys.modules.get("atlas.harness.sent_pictures")) is not None:
        sent_pictures._kept.clear()


@pytest.fixture(autouse=True)
def no_speech_model_downloads(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """No test downloads the real speech runtime or models (hundreds of MB): an install with no
    `http` of the test's own is refused at once, as an engine with no connection is."""

    def install(local_models: Any) -> None:
        import httpx

        def refused(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("tests download no speech model", request=request)

        monkeypatch.setattr(
            local_models,
            "_network",
            lambda: httpx.AsyncClient(transport=httpx.MockTransport(refused)),
        )

    unregister = _patch_when_loaded("atlas.local_models", install)
    try:
        yield
    finally:
        unregister()


@pytest.fixture(autouse=True)
def no_ocr_model_downloads(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """No test downloads Tesseract language data from GitHub unless it provides its own client."""

    def install(ocr_models: Any) -> None:
        import httpx

        def refused(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("tests download no OCR model", request=request)

        monkeypatch.setattr(
            ocr_models, "_network", lambda: httpx.Client(transport=httpx.MockTransport(refused))
        )

    unregister = _patch_when_loaded("atlas.ocr_models", install)
    try:
        yield
    finally:
        unregister()


@pytest.fixture(autouse=True)
def no_embedding_model_downloads(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """No test downloads the real local embedding ONNX weights (~110 MB) or calls OpenAI's real
    `/v1/embeddings` API: a call with no `http` of the test's own is refused at once."""

    def install_local(local_embeddings: Any) -> None:
        import httpx

        def refused(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("tests make no live embedding network calls", request=request)

        monkeypatch.setattr(
            local_embeddings,
            "_network",
            lambda: httpx.AsyncClient(transport=httpx.MockTransport(refused)),
        )

    def install_cloud(cloud_embeddings: Any) -> None:
        import httpx

        def refused(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("tests make no live embedding network calls", request=request)

        cloud_embeddings._clients.clear()
        monkeypatch.setattr(
            cloud_embeddings,
            "_network",
            lambda: httpx.AsyncClient(transport=httpx.MockTransport(refused)),
        )

    unreg_local = _patch_when_loaded("atlas.local_embeddings", install_local)
    unreg_cloud = _patch_when_loaded("atlas.integrations.cloud_embeddings", install_cloud)
    try:
        yield
    finally:
        unreg_local()
        unreg_cloud()
        if (cloud_embeddings := sys.modules.get("atlas.integrations.cloud_embeddings")) is not None:
            cloud_embeddings._clients.clear()


@pytest.fixture(autouse=True)
def fresh_onepassword_leases() -> Iterator[None]:
    """Each test starts and ends with no held 1Password brokered credential leases."""
    if (leases := sys.modules.get("atlas.approvals.onepassword_leases")) is not None:
        leases.revoke_all()
    if (broker := sys.modules.get("atlas.tools.onepassword_broker")) is not None:
        broker.show_requests_with(None)
    yield
    if (leases := sys.modules.get("atlas.approvals.onepassword_leases")) is not None:
        leases.revoke_all()
    if (broker := sys.modules.get("atlas.tools.onepassword_broker")) is not None:
        broker.show_requests_with(None)


@pytest.fixture(autouse=True)
def fresh_credential_values() -> Iterator[None]:
    """Each test starts knowing no credential values, as a new engine does."""
    forget_credential_values()
    yield
    forget_credential_values()


def forget_credential_values() -> None:
    """Forget every credential value the process has seen, as a new engine starts."""
    if (credential_values := _loaded("atlas.credential_values")) is None:
        return
    with credential_values._lock:
        credential_values._recent.clear()
        credential_values._generation = credential_values.generation() + 1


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
def quick_recovery_passes(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The engine's pass loops pass every 50 ms, not every half second, so a test's task never
    waits long for the next pass."""
    unregisters = [
        _patch_when_loaded(
            "atlas.api.engine_work",
            lambda mod: monkeypatch.setattr(mod, "PASS_EVERY", 0.05),
        ),
        *(
            _patch_when_loaded(
                name,
                lambda mod: monkeypatch.setattr(mod, "LOOK_EVERY", 0.05),
            )
            for name in (
                "atlas.api.source_observers",
                "atlas.api.linear_events",
                "atlas.api.github_routines",
                "atlas.api.first_discovery",
            )
        ),
        _patch_when_loaded(
            "atlas.api.task_recovery",
            lambda mod: monkeypatch.setattr(mod, "UPKEEP_EVERY", 0.5),
        ),
    ]
    try:
        yield
    finally:
        for unregister in unregisters:
            unregister()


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
    from tests.fakes import holds, report_turns, runs_due
    from tests.fakes.fake_openai import FakeOpenAI
    from tests.fakes.reviewer import allowed
    from tests.fakes.side_calls import (
        is_auto_review_call,
        is_coordinator_call,
        is_financial_call,
        is_side_call,
    )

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
    from tests.fakes.fake_openai import task_note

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
