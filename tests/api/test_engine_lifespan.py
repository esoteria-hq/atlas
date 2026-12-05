"""`create_app`'s lifespan only starts and stops the engine's work: a new client is a `Concern`
in `own_work._services` with what it needs, never a line of its own there (atlas/api/AGENTS.md,
docs/adr/2026-11-09-engine-services-declare-what-they-need.md). What a caller sees of that: every
client the app opens is closed once it stops, and none opens while it starts or stops but by the
engine's work, and the lifespan itself awaits and closes nothing but the engine's work."""

import ast
import textwrap
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.api.engine_work import EngineWork
from atlas.integrations.providers import Provider, Providers
from tests.fakes.clock import MovableClock
from tests.fakes.fake_blitz import FakeBlitz
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_tavily import FakeTavily

type Client = httpx.AsyncClient | httpx.Client

APP = Path(__file__).resolve().parents[2] / "atlas" / "api" / "app.py"
# What a lifespan would call to end a service of its own.
CLOSES = {"close", "aclose", "stop", "shutdown", "cancel", "terminate"}

THE_FIX = (
    "make the client a `Concern` in `own_work._services` with its `needs` and its `close`, so the"
    " engine's work opens it after what it needs and closes it before them"
)


@dataclass
class Opened:
    """Each client opened, and whether the engine's work was starting or stopping when it was."""

    clients: list[tuple[Client, bool]] = field(default_factory=list[tuple[Client, bool]])
    in_engine_work: int = 0

    def outside_engine_work(self, since: int) -> list[str]:
        return [_named(client) for client, inside in self.clients[since:] if not inside]

    def left_open(self) -> list[str]:
        return [_named(client) for client, _inside in self.clients if not client.is_closed]


def _named(client: Client) -> str:
    return f"{type(client).__name__} {str(client.base_url) or '(no base url)'}"


def counting_clients(monkeypatch: pytest.MonkeyPatch) -> Opened:
    """Notes each `httpx` client made from now on, and whether `EngineWork` was starting or
    stopping then."""
    opened = Opened()

    def noting(made: Callable[..., None]) -> Callable[..., None]:
        def init(client: Client, *args: Any, **kwargs: Any) -> None:
            made(client, *args, **kwargs)
            opened.clients.append((client, opened.in_engine_work > 0))

        return init

    def within(step: Callable[..., Awaitable[None]]) -> Callable[..., Awaitable[None]]:
        async def counted(work: EngineWork, *args: Any, **kwargs: Any) -> None:
            opened.in_engine_work += 1
            try:
                await step(work, *args, **kwargs)
            finally:
                opened.in_engine_work -= 1

        return counted

    for kind in (httpx.AsyncClient, httpx.Client):
        monkeypatch.setattr(kind, "__init__", noting(kind.__init__))
    for name in ("start", "stop"):
        monkeypatch.setattr(EngineWork, name, within(getattr(EngineWork, name)))
    return opened


def test_the_app_closes_every_client_it_opens_and_its_lifespan_opens_none_but_by_the_engines_work(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    fake_providers: dict[str, Provider],
    fake_cloud_computer: FakeCloudComputer,
    fake_tavily: FakeTavily,
    fake_blitz: FakeBlitz,
    clock: MovableClock,
) -> None:
    opened = counting_clients(monkeypatch)
    app = create_app(
        openai=fake_openai.client(),
        clock=clock,
        providers=Providers(*fake_providers.values()),
        cloud_computer=fake_cloud_computer.client(),
        web=fake_tavily.client(clock),
        blitz=fake_blitz.client(),
        learn_your_voice=False,
        run_briefs=False,
        restart_within=0,
    )
    made = len(opened.clients)
    with TestClient(app):
        pass
    by_the_lifespan = opened.outside_engine_work(made)

    assert by_the_lifespan == [], (
        f"The app's lifespan opened clients outside the engine's work: {by_the_lifespan}; {THE_FIX}"
    )
    assert opened.left_open() == [], (
        f"Clients still open after the app stopped: {opened.left_open()}; {THE_FIX}"
    )


def _work_of(call: ast.expr) -> bool:
    """Whether `call` is a call of one of the engine's work's methods: `work.stop()`."""
    return (
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and isinstance(call.func.value, ast.Name)
        and call.func.value.id == "work"
    )


def lifespan_services(source: str) -> list[str]:
    """What `_lifetime`'s lifespan in `source` holds open, awaits or closes besides `work`."""
    lifetime = next(
        node
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef) and node.name == "_lifetime"
    )
    found: list[str] = []
    for node in ast.walk(lifetime):
        if isinstance(node, ast.With | ast.AsyncWith):
            found += [ast.unparse(item.context_expr) for item in node.items]
        elif isinstance(node, ast.Await) and not _work_of(node.value):
            found.append(ast.unparse(node.value))
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in CLOSES
            and not _work_of(node)
        ):
            found.append(ast.unparse(node))
    return sorted(set(found))


def test_the_lifespan_starts_and_stops_nothing_but_the_engines_work() -> None:
    found = lifespan_services(APP.read_text())

    assert found == [], f"create_app's lifespan runs {found} itself: {THE_FIX}"


def test_the_check_sees_each_service_a_lifespan_could_run_itself() -> None:
    source = textwrap.dedent(
        """
        def _lifetime(work):
            @asynccontextmanager
            async def lifespan(app):
                await work.start()
                async with opened() as client:
                    pass
                try:
                    yield
                finally:
                    await work.stop()
                    await providers.aclose()
                    database.close()
            return lifespan
        """
    )

    assert lifespan_services(source) == ["database.close()", "opened()", "providers.aclose()"]
