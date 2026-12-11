"""POST /client/feedback: authenticated feedback notes with opt-in masked diagnostics."""

import base64
import gzip
import json
import stat
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas import debug_report, paths
from atlas.api import feedback_reports
from atlas.store import guest_feedback
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock

DESKTOP = {"X-Atlas-Client-Version": "0.1.10"}
PLANTED = "acme-planted-secret-9f8e7d6c"


def _gzip_b64(text: str) -> str:
    return base64.b64encode(gzip.compress(text.encode())).decode("ascii")


def _saved_diagnostics() -> list[Path]:
    folder = paths.feedback_diagnostics_dir()
    return sorted(folder.glob("*.json")) if folder.is_dir() else []


def test_unauthenticated_feedback_is_refused(browser: TestClient) -> None:
    response = browser.post(
        "/client/feedback",
        json={"words": "Great release", "include_diagnostics": False},
        headers=DESKTOP,
    )

    assert response.status_code == 401
    assert _saved_diagnostics() == []


def test_blank_or_empty_feedback_is_refused_with_400(client: TestClient) -> None:
    empty = client.post(
        "/client/feedback",
        json={"words": "", "include_diagnostics": False},
        headers=DESKTOP,
    )
    spaces = client.post(
        "/client/feedback",
        json={"words": "   \n\t  ", "include_diagnostics": False},
        headers=DESKTOP,
    )

    assert empty.status_code == 400
    assert spaces.status_code == 400
    assert _saved_diagnostics() == []


def test_opt_out_ignores_diagnostics_and_stores_only_the_note(client: TestClient) -> None:
    response = client.post(
        "/client/feedback",
        json={
            "words": "  Search feels fast today  ",
            "include_diagnostics": False,
            "diagnostics": {
                "platform": "darwin",
                "arch": "arm64",
                "app_version": "0.1.10",
                "cpu_cores": 8,
                "memory_gb": 16.0,
                "display_count": 1,
                "display_scales": [2.0],
            },
            "desktop_log_gzip_b64": _gzip_b64("should never be written\n"),
        },
        headers=DESKTOP,
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.json() == {
        "kept": True,
        "diagnostics_included": False,
        "diagnostics_id": None,
    }
    assert not paths.feedback_diagnostics_dir().exists()
    with closing(connect()) as database:
        said = guest_feedback.said(database)
    assert [(each.kind, each.words, each.diagnostics_id) for each in said] == [
        ("tell-us", "Search feels fast today", None)
    ]


def test_opt_in_masks_secrets_and_home_dir_and_writes_private_file(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths.key_file().write_text(f"ACME_SERVICE_TOKEN={PLANTED}\n")
    service_logs = tmp_path / "service-logs"
    service_logs.mkdir()
    home = str(Path.home())
    (service_logs / "engine.log").write_text(
        f"2026-12-11 engine started at {home}/work with key {PLANTED}\n"
    )

    def _places(_system: str = "") -> debug_report.Places:
        return debug_report.Places(
            service_logs=service_logs,
            install_log=None,
            crashes=paths.desktop_crashes_dir(),
            key_file=paths.key_file(),
        )

    monkeypatch.setattr(debug_report.Places, "here", staticmethod(_places))

    response = client.post(
        "/client/feedback",
        json={
            "words": "Sidebar stuttered on wake",
            "include_diagnostics": True,
            "diagnostics": {
                "platform": "darwin",
                "arch": "arm64",
                "app_version": "0.1.10",
                "electron_version": "35.0.0",
                "chrome_version": "134.0.0",
                "cpu_model": "Apple M4",
                "cpu_cores": 10,
                "memory_gb": 32.0,
                "display_count": 2,
                "display_scales": [2.0, 1.0],
            },
            "desktop_log_gzip_b64": _gzip_b64(
                f"2026-12-11 desktop opened {home}/notes token {PLANTED}\n"
            ),
        },
        headers=DESKTOP,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["kept"] is True
    assert body["diagnostics_included"] is True
    diagnostics_id = body["diagnostics_id"]
    assert isinstance(diagnostics_id, str) and diagnostics_id

    folder = paths.feedback_diagnostics_dir()
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    saved = folder / f"{diagnostics_id}.json"
    assert saved.is_file()
    assert stat.S_IMODE(saved.stat().st_mode) == 0o600

    raw_text = saved.read_text()
    assert PLANTED not in raw_text
    if home != "/":
        assert f"{home}/" not in raw_text

    stored = json.loads(raw_text)
    assert stored["diagnostics"]["platform"] == "darwin"
    assert stored["diagnostics"]["cpu_cores"] == 10
    assert stored["diagnostics"]["display_scales"] == [2.0, 1.0]
    assert "[REDACTED]" in stored["desktop_log"]
    assert "~/notes" in stored["desktop_log"]
    assert "[REDACTED]" in stored["engine_log"]
    assert "~/work" in stored["engine_log"]

    with closing(connect()) as database:
        said = guest_feedback.said(database)
    assert [(each.words, each.diagnostics_id) for each in said] == [
        ("Sidebar stuttered on wake", diagnostics_id)
    ]


def test_old_diagnostic_files_are_pruned_to_the_newest_limit(
    client: TestClient, clock: MovableClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(feedback_reports, "KEPT_DIAGNOSTICS", 3)
    ids: list[str] = []
    for index in range(5):
        clock.now += timedelta(seconds=1)
        response = client.post(
            "/client/feedback",
            json={
                "words": f"Feedback {index}",
                "include_diagnostics": True,
                "diagnostics": {
                    "platform": "linux",
                    "arch": "x64",
                    "app_version": "0.1.10",
                    "cpu_cores": 4,
                    "memory_gb": 16.0,
                    "display_count": 1,
                    "display_scales": [1.0],
                },
            },
            headers=DESKTOP,
        )
        assert response.status_code == 200
        ids.append(response.json()["diagnostics_id"])

    assert [path.name for path in _saved_diagnostics()] == sorted(
        f"{item}.json" for item in ids[2:]
    )


def test_payload_over_10_mib_is_refused_with_413(client: TestClient) -> None:
    oversized = b'{"words":"too big","include_diagnostics":true,"desktop_log_gzip_b64":"' + (
        b"A" * (feedback_reports.MAX_FEEDBACK_BYTES + 1)
    )
    response = client.post(
        "/client/feedback",
        content=oversized,
        headers={**DESKTOP, "Content-Type": "application/json"},
    )

    assert response.status_code == 413
    assert _saved_diagnostics() == []


def test_invalid_desktop_log_encoding_is_refused_with_400(client: TestClient) -> None:
    bad_b64 = client.post(
        "/client/feedback",
        json={
            "words": "bad base64",
            "include_diagnostics": True,
            "desktop_log_gzip_b64": "not!valid!base64",
        },
        headers=DESKTOP,
    )
    not_gzip = client.post(
        "/client/feedback",
        json={
            "words": "plain bytes",
            "include_diagnostics": True,
            "desktop_log_gzip_b64": base64.b64encode(b"plain text").decode("ascii"),
        },
        headers=DESKTOP,
    )

    assert bad_b64.status_code == 400
    assert not_gzip.status_code == 400
    assert _saved_diagnostics() == []


def test_open_diagnostics_folder_is_tightened_to_0700(client: TestClient) -> None:
    folder = paths.feedback_diagnostics_dir()
    folder.mkdir(parents=True)
    folder.chmod(0o755)

    response = client.post(
        "/client/feedback",
        json={"words": "Tighten permissions", "include_diagnostics": True},
        headers=DESKTOP,
    )

    assert response.status_code == 200
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700


def test_forget_everything_deletes_saved_feedback_diagnostics(client: TestClient, rpc: Rpc) -> None:
    response = client.post(
        "/client/feedback",
        json={
            "words": "Please look into this",
            "include_diagnostics": True,
            "diagnostics": {
                "platform": "darwin",
                "arch": "arm64",
                "app_version": "0.1.10",
                "cpu_cores": 8,
                "memory_gb": 16.0,
                "display_count": 1,
                "display_scales": [2.0],
            },
            "desktop_log_gzip_b64": _gzip_b64("desktop log line\n"),
        },
        headers=DESKTOP,
    )
    assert response.status_code == 200
    assert len(_saved_diagnostics()) == 1

    rpc.call("rep.forget")  # allow-word: rep

    assert _saved_diagnostics() == []
    with closing(connect()) as database:
        said = guest_feedback.said(database)
    assert [each.words for each in said] == ["Please look into this"]
