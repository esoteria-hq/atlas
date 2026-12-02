"""Actual Chrome and terminal child processes receive task runtime settings without service keys."""

import shlex
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.chrome import find_chrome
from cloud_computer.keys import hash_of
from tests.conftest import ASKER, KEY


def test_chrome_inherits_its_task_clock_without_the_service_environment(
    tmp_path: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    synthetic = "synthetic-service-key-never-for-chrome"
    monkeypatch.setenv("ATLAS_TEST_SERVICE_SECRET", synthetic)
    captured = tmp_path / "selected-environment.txt"
    executable = tmp_path / "chrome-wrapper"
    executable.write_text(
        "#!/bin/sh\n"
        + 'printf \'%s\\n\' "$ATLAS_TEST_SERVICE_SECRET" "$TZ" > '
        + shlex.quote(str(captured))
        + "\nexec "
        + shlex.quote(str(find_chrome()))
        + ' "$@"\n'
    )
    executable.chmod(0o700)
    app = create_app(
        data_dir=tmp_path / "service", key_hash=hash_of(KEY), headless=True, chrome=executable
    )
    with TestClient(
        app, headers={"Authorization": "Bearer " + KEY, "Atlas-Rep-Timezone": "Asia/Tokyo"}
    ) as service:
        opened = service.post("/browser/navigate", json={**ASKER, "url": pages + "/pricing.html"})
        assert opened.status_code == 200
        assert "$40 per seat" in opened.json()["snapshot"]
    assert captured.read_text().splitlines() == ["", "Asia/Tokyo"]


def test_terminal_children_do_not_inherit_service_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    synthetic = "synthetic-service-key-never-for-terminal"
    monkeypatch.setenv("ATLAS_TEST_SERVICE_SECRET", synthetic)
    app = create_app(data_dir=tmp_path / "service", key_hash=hash_of(KEY), headless=True)
    with TestClient(app, headers={"Authorization": "Bearer " + KEY}) as service:
        ran = service.post(
            "/terminal/run",
            json={
                **ASKER,
                "command": "sh -c 'printf %s \"$ATLAS_TEST_SERVICE_SECRET\"'; printf ready",
                "timeout": 10,
            },
        )
        assert ran.status_code == 200
        assert ran.json()["output"] == "ready"


def test_authenticated_proxy_configuration_is_not_exposed_to_helpers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    synthetic = "synthetic-private-proxy-password"
    monkeypatch.setenv("HTTPS_PROXY", "http://user:" + synthetic + "@proxy.invalid:8888")
    app = create_app(data_dir=tmp_path / "service", key_hash=hash_of(KEY), headless=True)
    with TestClient(app, headers={"Authorization": "Bearer " + KEY}) as service:
        ran = service.post(
            "/terminal/run",
            json={
                **ASKER,
                "command": "touch unexpectedly-ran; printf '%s' \"$HTTPS_PROXY\"",
                "timeout": 10,
            },
        )
        assert ran.status_code == 400
        assert synthetic not in ran.text
    assert not (tmp_path / "service" / "work" / "unexpectedly-ran").exists()


def test_public_proxy_configuration_remains_usable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    proxy = "http://127.0.0.1:8888"
    monkeypatch.setenv("HTTPS_PROXY", proxy)
    app = create_app(data_dir=tmp_path / "service", key_hash=hash_of(KEY), headless=True)
    with TestClient(app, headers={"Authorization": "Bearer " + KEY}) as service:
        ran = service.post(
            "/terminal/run",
            json={**ASKER, "command": "printf '%s' \"$HTTPS_PROXY\"", "timeout": 10},
        )
        assert ran.status_code == 200
        assert ran.json()["output"] == proxy
