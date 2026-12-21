"""When `atlas serve` starts downloading the local speech models by itself: once an app is on the
device line, never for the engine's own Device alone, which a headless server always has; and only
for a press on this engine."""

import sys
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import local_models, paths
from atlas.api import own_work
from atlas.api.app import create_app
from atlas.devices.devices import ENGINE_DEVICE_ID
from atlas.local_models import LocalModels
from atlas.speech_models import NEMOTRON_MULTILINGUAL, SPEAKER_LABELS, VOICE_DETECTOR, LocalModel
from atlas.voice import local_stt
from tests.api.fake_mac import mac_on_the_line
from tests.api.rep_client import rep_client
from tests.waits import until

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="Atlas pins no local speech runtime for Windows"
)


@pytest.fixture
def fetched(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    asked: list[str] = []

    async def fetch(self: LocalModels, *models: LocalModel, http: object = None) -> None:
        asked.extend(model.id for model in models)

    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    monkeypatch.setattr(own_work, "LOCAL_MODELS_EVERY", 0.01)
    monkeypatch.setattr(local_models.LocalModels, "fetch", fetch)
    return asked


@pytest.fixture
def looked(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    looks: list[bool] = []
    keep_ready = local_models.LocalModels.keep_ready

    async def looking(
        self: LocalModels, model: LocalModel, *, desktop_on_line: bool, now: float
    ) -> None:
        looks.append(desktop_on_line)
        await keep_ready(self, model, desktop_on_line=desktop_on_line, now=now)

    monkeypatch.setattr(local_models.LocalModels, "keep_ready", looking)
    return looks


@pytest.fixture
def app_options(fetched: list[str], looked: list[bool]) -> dict[str, Any]:
    return {"run_briefs": False, "own_work": frozenset({"local_models"})}


def test_the_engines_own_device_alone_starts_no_download_and_an_app_does(
    client: TestClient, fetched: list[str], looked: list[bool]
) -> None:
    with mac_on_the_line(client, device_id=ENGINE_DEVICE_ID, platform="linux"):
        attached = len(looked)
        until(lambda: len(looked) >= attached + 3)
        assert fetched == []
        with mac_on_the_line(client, device_id="mac-1"):
            expected = {NEMOTRON_MULTILINGUAL.id, VOICE_DETECTOR.id, SPEAKER_LABELS.id}
            until(lambda: set(fetched) == expected)


def test_a_press_on_another_engine_starts_no_download_here(
    client: TestClient, fetched: list[str], looked: list[bool]
) -> None:
    other = rep_client(create_app())
    with other.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        assert socket.receive_json() == {"type": "error", "code": "stt_preparing"}

    pressed = len(looked)
    until(lambda: len(looked) >= pressed + 3)
    assert fetched == []


def test_the_engine_hears_its_model_once_before_the_first_press(
    client: TestClient, looked: list[bool], monkeypatch: pytest.MonkeyPatch
) -> None:
    warmed: list[str] = []

    async def warm_up(model: LocalModel) -> None:
        warmed.append(model.id)

    def on_disk(*models: LocalModel) -> local_models.Installed:
        return local_models.location()

    monkeypatch.setattr(local_stt, "warm_up", warm_up)
    monkeypatch.setattr(local_models, "on_disk", on_disk)

    # The loop may have looked before the stand-ins went in, and warms after a look's three
    # keep_ready calls: wait for the warm-up, then for two more whole looks.
    until(lambda: bool(warmed))
    after = len(looked)
    until(lambda: len(looked) >= after + 6)
    assert warmed == [NEMOTRON_MULTILINGUAL.id]


def test_with_deepgram_chosen_a_downloads_partial_file_is_cleared(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Someone who switched to Deepgram mid-download shouldn't keep up to 700 MB of it."""
    monkeypatch.setenv("DEEPGRAM_API_KEY", "dg-test")
    paths.config_file().write_text("voice:\n  speech_model: deepgram-nova-3\n")
    folder = paths.local_models_dir()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{NEMOTRON_MULTILINGUAL.weights.name}.partial").write_bytes(b"par")

    with rep_client(create_app(run_briefs=False, own_work=frozenset({"local_models"}))):
        pass

    assert list(folder.glob("*.partial")) == []


def test_with_deepgram_for_dictate_alone_the_meetings_partial_file_is_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Deepgram key alone leaves meetings heard here, and their next download goes on from it."""
    monkeypatch.setenv("DEEPGRAM_API_KEY", "dg-test")
    folder = paths.local_models_dir()
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / f"{NEMOTRON_MULTILINGUAL.weights.name}.partial"
    partial.write_bytes(b"par")

    with rep_client(create_app(run_briefs=False, own_work=frozenset({"local_models"}))):
        pass

    assert partial.read_bytes() == b"par"
