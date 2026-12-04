"""The engine starts and stops from its one declaration (`api.own_work.concerns`): with all of it
running (every concern `atlas serve` runs, the apps' watch and the briefs), every declared service
and piece of work starts as the engine starts and closes as it stops, each after what it needs
(docs/adr/2026-11-09-engine-services-declare-what-they-need.md)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.api.engine_work import EngineWork
from atlas.api.own_work import ALL_OWN_WORK
from atlas.integrations.providers import Providers
from tests.api.conftest import FakeMeetingTranscriber
from tests.fakes.clock import MovableClock
from tests.fakes.fake_blitz import FakeBlitz
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_tavily import FakeTavily
from tests.fakes.fake_typesafe import FakeTypeSafe


def test_every_declared_concern_starts_with_the_engine_and_closes_when_it_stops(
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    fake_tavily: FakeTavily,
    fake_blitz: FakeBlitz,
    clock: MovableClock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The engine's own Device reads files from HOME: an empty stand-in, never the developer's.
    monkeypatch.setenv("HOME", str(tmp_path / "stand-in-home"))
    app = create_app(
        openai=fake_openai.client(),
        clock=clock,
        providers=Providers(),
        cloud_computer=fake_cloud_computer.client(),
        web=fake_tavily.client(clock),
        blitz=fake_blitz.client(),
        meeting_transcriber=FakeMeetingTranscriber(),
        learn_your_voice=False,
        observe_sources=True,
        run_briefs=True,
        own_work=ALL_OWN_WORK,
        decider=FakeTypeSafe(),
        restart_within=0,
    )
    work: EngineWork = app.state.engine_work
    declared = work.names

    with TestClient(app):
        assert work.started == declared
        assert work.closed == []

    assert work.closed == declared[::-1]
    assert {"database", "agent", "one_off_tasks", "source_observers", "briefs"} <= set(declared)
