"""`mac_file.read` of a picture a coding job on a Linux app saved: the website reads it from the
computer the job ran on, which has no Files, by asking that app for what the job saved
(`coding.artifact`); a Mac job's picture is still read through Files on the Mac."""

import base64

from fastapi.testclient import TestClient

from tests.api.fake_mac import mac_on_the_line
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc
from tests.api.test_ws_coding_job_on_the_mac import launched_always
from tests.api.test_ws_coding_jobs import named as named
from tests.fakes.fake_openai import FakeOpenAI

PICTURE = b"\x89PNG\r\n\x1a\nlogin page"


def _saved(path: str) -> dict[str, object]:
    return {
        "path": path,
        "data": base64.b64encode(PICTURE).decode(),
        "size": len(PICTURE),
        "end": True,
        "fingerprint": "cd" * 32,
        "changed": 1_800_000_000.0,
    }


def test_a_linux_jobs_saved_picture_is_read_from_the_computer_it_ran_on(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(
        client, "mac_commands", platform="linux", name="Rowan's ThinkPad"
    ) as computer:
        _, job_id, _ = launched_always(client, rpc, fake_openai, computer)
        path = f"~/Atlas/coding-jobs/{job_id}/repo/atlas-artifacts/login.png"
        request = rpc.send("mac_file.read", {"path": path, "offset": 0})
        ask = computer.next_ask()
        computer.answer(ask, _saved(path))
        read = rpc.answer(request)

    assert (ask["method"], ask["params"]) == (
        "coding.artifact",
        {"path": path, "fingerprint": None, "offset": 0},
    )
    assert base64.b64decode(read["data"]) == PICTURE
    assert (read["name"], read["folder"], read["end"]) == (
        "login.png",
        f"~/Atlas/coding-jobs/{job_id}/repo/atlas-artifacts",
        True,
    )
    assert (read["device_id"], read["device_name"]) == ("mac-1", "Rowan's ThinkPad")


def test_a_mac_jobs_saved_picture_is_read_through_files_on_the_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands", "mac_files") as mac:
        _, job_id, _ = launched_always(client, rpc, fake_openai, mac)
        path = f"~/Atlas/coding-jobs/{job_id}/repo/atlas-artifacts/login.png"
        request = rpc.send("mac_file.read", {"path": path, "offset": 0})
        ask = mac.next_ask()
        mac.answer(ask, _saved(path))
        read = rpc.answer(request)

    assert (ask["method"], ask["params"]) == (
        "files.read",
        {"path": path, "fingerprint": None, "offset": 0},
    )
    assert base64.b64decode(read["data"]) == PICTURE
