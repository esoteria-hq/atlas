"""HTTP visual upload, meeting.get kept visuals, and recording.visual RPC tests."""

import base64
import hashlib
import io
import stat
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from atlas.api import recordings
from atlas.store import meeting_visuals
from tests.api.conftest import FakeMeetingTranscriber
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.test_meeting_promises import recorded_meeting, wait_write_up
from tests.api.test_meeting_recordings import register
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_write_up_parts_call


def _png_bytes(width: int = 16, height: int = 12) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=(20, 120, 200)).save(buf, format="PNG")
    return buf.getvalue()


def _jpeg_bytes(width: int = 20, height: int = 10) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=(200, 80, 40)).save(buf, format="JPEG")
    return buf.getvalue()


def test_visual_upload_rejects_bad_auth_tags_types_and_sizes(
    client: TestClient,
    browser: TestClient,
    rpc: Rpc,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recording_id, _ = register(rpc)
    png = _png_bytes(32, 24)
    url = f"/recordings/{recording_id}/visuals/S1"

    assert (
        browser.put(
            url, params={"at_sec": 12.5}, headers={"content-type": "image/png"}, content=png
        ).status_code
        == 401
    )
    assert (
        client.put(
            f"/recordings/{uuid.uuid4()}/visuals/S1",
            params={"at_sec": 12.5},
            headers={"content-type": "image/png"},
            content=png,
        ).status_code
        == 404
    )
    for bad_tag in ("S0", "s1", "X1", "S100000"):
        assert (
            client.put(
                f"/recordings/{recording_id}/visuals/{bad_tag}",
                params={"at_sec": 1.0},
                headers={"content-type": "image/png"},
                content=png,
            ).status_code
            == 400
        )
    assert (
        client.put(
            url,
            params={"at_sec": 1.0},
            headers={"content-type": "image/gif"},
            content=png,
        ).status_code
        == 415
    )
    assert (
        client.put(
            url,
            params={"at_sec": -1.0},
            headers={"content-type": "image/png"},
            content=png,
        ).status_code
        == 422
    )
    assert (
        client.put(
            url,
            params={"at_sec": 1.0},
            headers={"content-type": "image/png"},
            content=b"",
        ).status_code
        == 400
    )

    monkeypatch.setattr(recordings, "MAX_VISUAL_BYTES", 64)
    too_big = client.put(
        f"/recordings/{recording_id}/visuals/S2",
        params={"at_sec": 90.0},
        headers={"content-type": "image/png"},
        content=bytes(65),
    )
    assert too_big.status_code == 413
    assert not meeting_visuals.visual_path(recording_id, "S2", "image/png").exists()


def test_visual_upload_stores_with_0600_and_replaces_across_media_types(
    client: TestClient,
    rpc: Rpc,
) -> None:
    recording_id, _ = register(rpc)
    png = _png_bytes(32, 24)
    url = f"/recordings/{recording_id}/visuals/S1"

    stored = client.put(
        url,
        params={"at_sec": 75.5, "caption": "  weekly   signups chart  "},
        headers={"content-type": "image/png; charset=binary"},
        content=png,
    )
    assert stored.status_code == 200
    assert stored.json() == {"recording_id": recording_id, "tag": "S1", "stored": True}
    saved_path = meeting_visuals.visual_path(recording_id, "S1", "image/png")
    assert saved_path.read_bytes() == png
    assert stat.S_IMODE(saved_path.stat().st_mode) == 0o600

    visual = rpc.call("recording.visual", {"recording_id": recording_id, "tag": "S1"})
    assert visual == {
        "tag": "S1",
        "at_sec": 75.5,
        "caption": "weekly signups chart",
        "media_type": "image/png",
        "data": base64.b64encode(png).decode(),
        "width": 32,
        "height": 24,
    }

    jpeg = _jpeg_bytes(40, 20)
    replaced = client.put(
        url,
        params={"at_sec": 80.0, "caption": "updated chart"},
        headers={"content-type": "image/jpeg"},
        content=jpeg,
    )
    assert replaced.status_code == 200
    assert not saved_path.exists()
    assert meeting_visuals.visual_path(recording_id, "S1", "image/jpeg").read_bytes() == jpeg


def test_visual_upload_enforces_max_frames_per_recording(
    client: TestClient,
    rpc: Rpc,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(recordings, "MAX_VISUALS_PER_RECORDING", 2)
    recording_id, _ = register(rpc)
    png = _png_bytes()

    for idx in (1, 2):
        resp = client.put(
            f"/recordings/{recording_id}/visuals/S{idx}",
            params={"at_sec": float(idx * 10)},
            headers={"content-type": "image/png"},
            content=png,
        )
        assert resp.status_code == 200

    overflow = client.put(
        f"/recordings/{recording_id}/visuals/S3",
        params={"at_sec": 30.0},
        headers={"content-type": "image/png"},
        content=png,
    )
    assert overflow.status_code == 400

    overwrite_existing = client.put(
        f"/recordings/{recording_id}/visuals/S1",
        params={"at_sec": 12.0},
        headers={"content-type": "image/png"},
        content=png,
    )
    assert overwrite_existing.status_code == 200


def test_recording_visual_rpc_errors_on_missing_or_invalid_tag(rpc: Rpc) -> None:
    recording_id, _ = register(rpc)
    with pytest.raises(RpcError, match="-32602"):
        rpc.call("recording.visual", {"recording_id": recording_id, "tag": "S1"})
    with pytest.raises(RpcError, match="-32602"):
        rpc.call("recording.visual", {"recording_id": str(uuid.uuid4()), "tag": "S1"})
    with pytest.raises(RpcError, match="-32602"):
        rpc.call("recording.visual", {"recording_id": recording_id, "tag": "S0"})


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


def test_meeting_get_returns_only_kept_visuals_after_write_up_reconciliation(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_id, recording_id = recorded_meeting(rpc, browser, fake_google, meeting_transcriber)
    chart_png = _png_bytes(64, 48)
    agenda_png = _png_bytes(10, 10)
    assert (
        client.put(
            f"/recordings/{recording_id}/visuals/S1",
            params={"at_sec": 195.0, "caption": "initial chart"},
            headers={"content-type": "image/png"},
            content=chart_png,
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"/recordings/{recording_id}/visuals/S2",
            params={"at_sec": 300.0, "caption": "agenda slide"},
            headers={"content-type": "image/png"},
            content=agenda_png,
        ).status_code
        == 200
    )

    meeting_transcriber.turns = [
        {"at_sec": 195.0, "speaker": "You", "text": "Signups rose twenty percent this week."}
    ]
    fake_openai.reply("## Outcome\nWeekly signups rose 20%.")
    parts_reply: Json = {
        "summary": (
            "- Weekly signups rose 20% [screen s1 at 99:99 - weekly signups line chart]\n"
            "- Dropped tag [screen S99 - fake]"
        ),
        "decisions": [],
        "risks": [],
        "promises": [],
        "moments": [],
    }
    fake_openai.reply(parts_reply, when=is_write_up_parts_call)
    assert client.put(f"/recordings/{recording_id}/audio", content=b"audio").status_code == 200

    read = wait_write_up(rpc, meeting_id)
    write_up = read["recording"]["write_up"]
    assert write_up["summary"] == (
        "- Weekly signups rose 20% [screen S1 at 03:15 - weekly signups line chart]\n- Dropped tag"
    )
    assert write_up["visuals"] == [
        {
            "tag": "S1",
            "at_sec": 195.0,
            "caption": "weekly signups line chart",
            "media_type": "image/png",
            "width": 64,
            "height": 48,
        }
    ]
    fetched = rpc.call("recording.visual", {"recording_id": recording_id, "tag": "S1"})
    assert fetched["data"] == base64.b64encode(chart_png).decode()
    assert fetched["caption"] == "weekly signups line chart"
    assert hashlib.sha256(base64.b64decode(fetched["data"])).hexdigest() == (
        hashlib.sha256(chart_png).hexdigest()
    )
