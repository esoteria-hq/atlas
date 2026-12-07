"""Every answer names the Atlas release the service comes from, a refusal included, so the engine
can tell which cloud computers it works with."""

import tomllib
from pathlib import Path

from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.keys import hash_of
from cloud_computer.release_version import VERSION_HEADER
from tests.conftest import GIVE_UP_AFTER, KEY

PROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def test_answers_and_refusals_name_the_release(tmp_path: Path) -> None:
    release = tomllib.loads(PROJECT.read_text())["project"]["version"]
    app = create_app(
        data_dir=tmp_path, key_hash=hash_of(KEY), headless=True, give_up_after=GIVE_UP_AFTER
    )
    with TestClient(app) as service:
        answered = service.get("/activity", headers={"Authorization": f"Bearer {KEY}"})
        refused = service.get("/activity", headers={"Authorization": "Bearer nope"})

    assert answered.status_code == 200
    assert answered.headers[VERSION_HEADER] == release
    assert refused.status_code == 401
    assert refused.headers[VERSION_HEADER] == release
