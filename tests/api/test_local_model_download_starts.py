"""When `atlas serve` starts downloading the local speech model by itself: once an app is on the
device line, never for the engine's own Device alone, which a headless server always has."""

import sys
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import local_models
from atlas.api import own_work
from atlas.devices.devices import ENGINE_DEVICE_ID
from atlas.speech_models import PARAKEET_V3, LocalModel
from tests.api.fake_mac import mac_on_the_line
from tests.waits import until

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="Atlas pins no local speech runtime for Windows"
)


@pytest.fixture
def fetched(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    asked: list[str] = []

    async def fetch(model: LocalModel) -> None:
        asked.append(model.id)

    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    monkeypatch.setattr(own_work, "LOCAL_MODELS_EVERY", 0.01)
    monkeypatch.setattr(local_models, "ENGINE", local_models.LocalModels())
    monkeypatch.setattr(local_models.ENGINE, "fetch", fetch)
    return asked


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": frozenset({"local_models"})}


def test_the_engines_own_device_alone_starts_no_download_and_an_app_does(
    client: TestClient, fetched: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    looked: list[bool] = []
    keep_ready = local_models.ENGINE.keep_ready

    async def looking(model: LocalModel, *, desktop_on_line: bool, now: float) -> None:
        looked.append(desktop_on_line)
        await keep_ready(model, desktop_on_line=desktop_on_line, now=now)

    monkeypatch.setattr(local_models.ENGINE, "keep_ready", looking)

    with mac_on_the_line(client, device_id=ENGINE_DEVICE_ID, platform="linux"):
        attached = len(looked)
        until(lambda: len(looked) >= attached + 3)
        assert fetched == []
        with mac_on_the_line(client, device_id="mac-1"):
            until(lambda: fetched)

    assert set(fetched) == {PARAKEET_V3.id}
