"""The release endpoint: on boot, a cloud computer takes its key's hash and the server's release
of its service from here. It knows each machine by its private address and answers nothing
else."""

import hashlib
import io
import tarfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas.machines.records import MachineRecord, Records
from atlas.machines.release_endpoint import create_release_endpoint

RELEASE = "0ab5581c0ffe"
KEY = "machine-key-for-alice"


@pytest.fixture
def release_root(tmp_path: Path) -> Path:
    """A release as the server keeps it: the service's project and its provisioning, and more."""
    root = tmp_path / "release"
    for name, text in {
        "cloud_computer/pyproject.toml": "[project]\nname = 'cloud-computer'\n",
        "cloud_computer/cloud_computer/app.py": "app = None\n",
        "cloud_computer/tests/test_app.py": "def test(): ...\n",
        "infra/cloud-computer/provision.sh": "#!/usr/bin/env bash\n",
        "atlas/cli.py": "main = None\n",
    }.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    return root


@pytest.fixture
def records(tmp_path: Path) -> Records:
    records = Records(tmp_path / "machines.json")
    records.add("alice", MachineRecord("i-0001", "10.0.1.11", KEY))
    return records


def endpoint(records: Records, release_root: Path, address: str) -> TestClient:
    app = create_release_endpoint(records, release_root, release=lambda: RELEASE)
    return TestClient(app, client=(address, 50_000))


def test_a_machine_is_given_its_keys_hash_and_the_release(
    records: Records, release_root: Path
) -> None:
    answer = endpoint(records, release_root, "10.0.1.11").get("/machine")

    assert answer.json() == {
        "release": RELEASE,
        "key_sha256": hashlib.sha256(KEY.encode()).hexdigest(),
    }


def test_an_address_that_is_no_machine_is_refused(records: Records, release_root: Path) -> None:
    stranger = endpoint(records, release_root, "10.0.1.99")

    assert stranger.get("/machine").status_code == 404
    assert stranger.get("/bundle.tar.gz").status_code == 404


def test_the_bundle_holds_the_service_and_its_provisioning_stamped_with_the_release(
    records: Records, release_root: Path
) -> None:
    answer = endpoint(records, release_root, "10.0.1.11").get("/bundle.tar.gz")

    with tarfile.open(fileobj=io.BytesIO(answer.content)) as bundle:
        names = set(bundle.getnames())
        stamp = bundle.extractfile("cloud-computer/cloud_computer/RELEASE")
        assert stamp is not None and stamp.read() == f"{RELEASE}\n".encode()
    assert {
        "cloud-computer/cloud_computer/pyproject.toml",
        "cloud-computer/cloud_computer/cloud_computer/app.py",
        "cloud-computer/infra/provision.sh",
    } <= names
    assert not any("/tests" in name or "atlas/" in name for name in names)


def test_while_signing_is_on_a_machine_is_given_atlass_signing_key(
    records: Records, release_root: Path
) -> None:
    signing = {"key": "n4Ni-HpISpVObnQMW0wOhCKROaIKqKtW_2ZYb2p9KcU", "agent": "https://atlas.test"}
    app = create_release_endpoint(
        records, release_root, release=lambda: RELEASE, web_bot_auth=lambda: signing
    )

    answer = TestClient(app, client=("10.0.1.11", 50_000)).get("/machine").json()

    # Its Chrome signs with it (cloud_computer/web_bot_auth.py); off, the answer has none and
    # the machine removes the one it had (test_a_machine_is_given_its_keys_hash_and_the_release).
    assert answer["web_bot_auth"] == signing
