"""A fresh read that fails once the work stopped being the run's, or once the user switched
proactivity off while it was in flight, asks the user nothing: the work is left as the user left it
or made ready for when proactivity is back on, never stuck on a "restore access" card or fenced
(.scratch/fresh-reads/issues/02)."""

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas import paths
from atlas.api import (
    device_current,
    device_event_context,
    event_context,
    google_current,
    graph_current,
)
from atlas.authority import AuthorityChanged
from atlas.config import Efforts, LanguageModelConfig
from atlas.connections.reach import Using
from atlas.devices.devices import NotAnswered, Refused
from atlas.harness.agent import Agent
from atlas.integrations import google_event_bindings, graph_event_bindings
from atlas.integrations.errors import ProviderError
from atlas.integrations.google import GOOGLE_SCOPES
from atlas.integrations.microsoft import MICROSOFT_SCOPES
from atlas.integrations.providers import Providers
from atlas.proactive import events
from atlas.store import (
    device_source_bootstraps,
    device_watches,
    devices,
    observations,
    tasks,
)
from atlas.store.connections import save_connection
from atlas.store.db import connect
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.anyio

NOW = 1791532800.0
ROUTE = "a" * 32


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


@pytest.fixture
def agent(database: sqlite3.Connection, fake_openai: FakeOpenAI) -> Agent:
    return Agent(
        database,
        fake_openai.client(),
        language_model=LanguageModelConfig(
            model="gpt-6-luna",
            effort=Efforts(
                run="high",
                compression_summary="high",
                memory_upkeep="high",
                title="none",
                rolodex="low",
                vision="medium",
            ),
            compress_at_tokens=250_000,
        ),
        profile="dana",
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
    )


def _google(database: sqlite3.Connection) -> observations.Observation:
    account = save_connection(
        database,
        provider="google",
        address="dana@acme.com",
        name="Dana",
        scopes=tuple(GOOGLE_SCOPES),
        now=NOW,
    )
    google_event_bindings.save(
        ROUTE, google_event_bindings.Binding(account.id, "calendar", ("primary",), 1)
    )
    return observations.Observation(
        "google.calendar",
        account.id,
        "primary:event-1",
        "v1",
        NOW,
        {
            "route": ROUTE,
            "binding_revision": 1,
            "account_grants": observations.grants_of(account),
            "selected_resource": "primary",
            "item": "event-1",
        },
    )


def _graph(database: sqlite3.Connection) -> observations.Observation:
    account = save_connection(
        database,
        provider="microsoft",
        address="dana@acme.com",
        name="Dana",
        scopes=tuple(MICROSOFT_SCOPES),
        now=NOW,
    )
    graph_event_bindings.save(
        ROUTE,
        graph_event_bindings.Binding(
            account.id,
            "me/events",
            "calendar",
            "s" * 32,
            "subscription-1",
            1,
            "https://atlas.example/events/graph/" + ROUTE,
            NOW + 86400,
        ),
    )
    return observations.Observation(
        "graph.calendar",
        account.id,
        "me/events/event-1",
        "v1",
        NOW,
        {
            "route": ROUTE,
            "binding_revision": 1,
            "account_grants": observations.grants_of(account),
        },
    )


def _device(database: sqlite3.Connection) -> observations.Observation:
    devices.seen(
        database, "mac-1", name="Dana's Mac", platform="macos", connectors=["apple_notes"], now=NOW
    )
    scope = device_source_bootstraps.observe(database, "mac-1", ["apple_notes"], changed=True)
    assert scope is not None
    watch = device_watches.save(
        database, "mac-1", "apple_notes", "note-1", scope, True, None, None, None, NOW
    )
    return observations.Observation(
        "device.note",
        "device:mac-1",
        "note-1",
        "v1",
        NOW,
        {
            "watch_id": watch.id,
            "watch_revision": watch.revision,
            "device_id": "mac-1",
            "connector": "apple_notes",
        },
    )


# Each source with the gap: how its observation is set up, where its provider is read, and the
# read errors it meets: one the source may answer next time, one only the user can fix, and the
# authority check every request runs, which fails once the work ended or proactivity went off.
_SOURCES: dict[
    str, tuple[Callable[[sqlite3.Connection], observations.Observation], Any, str, list[Exception]]
] = {
    "google": (
        _google,
        google_current,
        "snapshot",
        [
            ProviderError("failed", "Google failed."),
            ProviderError("not_allowed", "Google refused the read."),
            AuthorityChanged("The Google source selection or task ownership changed."),
        ],
    ),
    "graph": (
        _graph,
        graph_current,
        "snapshot",
        [
            ProviderError("failed", "Microsoft failed."),
            ProviderError("not_allowed", "Microsoft refused the read."),
            AuthorityChanged("The Graph binding, grant or Task ownership changed."),
        ],
    ),
    "device": (
        _device,
        device_current,
        "snapshot",
        [
            NotAnswered("The Mac did not answer.", asked=True),
            Refused("switched_off", "Notes is switched off on the Mac."),
            AuthorityChanged("The Device source selection or Task ownership changed."),
        ],
    ),
}
_CASES = [
    (source, index)
    for source, (_, _, _, errors) in _SOURCES.items()
    for index in range(len(errors))
]


async def _read_failing(
    agent: Agent,
    database: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
    source: str,
    index: int,
    meanwhile: Callable[[tasks.Task], None],
) -> tasks.Task:
    """The source's work, admitted and claimed, read while `meanwhile` happens and the read
    then fails with the source's error `index`."""
    setup, module, attribute, errors = _SOURCES[source]
    observation = setup(database)
    task_id = events.enqueue(agent, database, observation, NOW)
    assert task_id is not None
    claimed = tasks.claim(database, task_id, "engine", now=NOW)
    assert claimed is not None

    async def failing(*args: object, **kwargs: object) -> object:
        meanwhile(claimed)
        raise errors[index]

    monkeypatch.setattr(module, attribute, failing)

    def on_the_line(found: object, change: observations.Observation) -> bool:
        return True

    monkeypatch.setattr(device_event_context, "online", on_the_line)
    providers = Providers(FakeGoogle().provider(), FakeMicrosoft().provider())
    clock = lambda: datetime.fromtimestamp(NOW, UTC)  # noqa: E731 - a one-line clock reads plainer as a lambda
    prepared = await event_context.prepare(
        agent,
        Using(database, providers, clock),
        claimed,
        devices=object(),  # pyright: ignore[reportArgumentType] - nothing here reaches the devices
    )
    assert prepared is False
    return claimed


def _stuck(database: sqlite3.Connection, task_id: str) -> bool:
    return bool(
        database.execute(
            "SELECT 1 FROM stuck_cards WHERE task_id=? OR stuck_task_id=?", (task_id, task_id)
        ).fetchone()
    )


def _fenced(database: sqlite3.Connection, task_id: str) -> bool:
    return tasks.fenced_because(database, task_id) is not None


@pytest.mark.parametrize(("source", "index"), _CASES)
async def test_a_read_failing_after_proactivity_went_off_leaves_the_work_ready(
    agent: Agent,
    database: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
    source: str,
    index: int,
) -> None:
    def switched_off(_task: tasks.Task) -> None:
        paths.config_file().write_text("proactivity:\n  enabled: false\n")

    claimed = await _read_failing(agent, database, monkeypatch, source, index, switched_off)

    found = tasks.find(database, claimed.id)
    assert found is not None
    assert (found.status, found.wait_reason) == ("ready", None)
    assert not _stuck(database, claimed.id)
    assert not _fenced(database, claimed.id)


@pytest.mark.parametrize(("source", "index"), _CASES)
async def test_a_read_failing_after_the_user_stopped_the_work_leaves_it_stopped(
    agent: Agent,
    database: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
    source: str,
    index: int,
) -> None:
    def stopped(task: tasks.Task) -> None:
        tasks.stop(database, task.id, now=NOW)

    claimed = await _read_failing(agent, database, monkeypatch, source, index, stopped)

    found = tasks.find(database, claimed.id)
    assert found is not None
    assert found.status == "stopped"
    assert not _stuck(database, claimed.id)
    assert not _fenced(database, claimed.id)
