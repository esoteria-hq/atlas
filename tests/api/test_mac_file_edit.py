"""WriteFile and EditFile with machineId write and patch files on the user's computer over the
device line without a cloud computer, routed through the shared action decision path."""

import base64
import json
from contextlib import closing

from fastapi.testclient import TestClient

from atlas.store import device_receipts
from atlas.store.db import connect
from tests.api.fake_mac import mac_on_the_line, start_run
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import card_of, decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI


def test_write_file_with_machine_id_works_without_a_cloud_computer_after_card_approval(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    arguments = {
        "path": "~/Work/plan.md",
        "content": "# Plan\nShip local edits.\n",
        "machineId": "mac-1",
        "replace": True,
    }
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "WriteFile", arguments)
        card = card_of(rpc.events_until_complete())
        assert card["kind"] == "tool.action"

        decide(rpc, card, "approve")
        ask = mac.next_ask()
        assert ask["method"] == "files.write"
        assert ask["params"]["path"] == "~/Work/plan.md"
        assert ask["params"]["replace"] is True
        assert base64.b64decode(ask["params"]["data"]).decode() == "# Plan\nShip local edits.\n"
        mac.answer(ask, {"path": "~/Work/plan.md", "trashed": ["~/Work/plan.md"]})
        done = updates_until_settled(rpc)[-1]

    result = json.loads(done["body"]["action_result"])
    assert result["machineId"] == "mac-1"
    assert result["path"] == "~/Work/plan.md"
    assert result["trashed"] == ["~/Work/plan.md"]
    with closing(connect()) as db:
        receipts = device_receipts.known(db, "mac-1", "mac_files", "~/Work/plan.md")
    assert [row["kind"] for row in receipts] == ["files.write"]


def test_edit_file_with_machine_id_patches_on_the_mac_after_card_approval(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    arguments = {
        "path": "~/Work/plan.md",
        "old_string": "Ship local edits.",
        "new_string": "Shipped local edits.",
        "machineId": "mac-1",
    }
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "EditFile", arguments)
        card = card_of(rpc.events_until_complete())
        assert card["kind"] == "tool.action"

        decide(rpc, card, "approve")
        ask = mac.next_ask()
        assert ask["method"] == "files.patch"
        assert ask["params"] == {
            "path": "~/Work/plan.md",
            "old_string": "Ship local edits.",
            "new_string": "Shipped local edits.",
            "replace_all": False,
            "fingerprint": None,
        }
        mac.answer(
            ask,
            {
                "path": "~/Work/plan.md",
                "replaced": 1,
                "diff": (
                    "--- ~/Work/plan.md\n+++ ~/Work/plan.md\n"
                    "-Ship local edits.\n+Shipped local edits."
                ),
                "trashed": ["~/Work/plan.md"],
            },
        )
        done = updates_until_settled(rpc)[-1]

    result = json.loads(done["body"]["action_result"])
    assert result["machineId"] == "mac-1"
    assert result["replaced"] == 1
    assert result["trashed"] == ["~/Work/plan.md"]
    with closing(connect()) as db:
        receipts = device_receipts.known(db, "mac-1", "mac_files", "~/Work/plan.md")
    assert [row["kind"] for row in receipts] == ["files.patch"]


def _setup_linux_engine(
    tmp_path: object, monkeypatch: object, app_options: dict[str, object], request: object
) -> tuple[object, Rpc]:
    from pathlib import Path
    from typing import Any

    from atlas import config_profile, paths
    from tests.api.rpc import RpcError
    from tests.waits import until

    mp: Any = monkeypatch
    req: Any = request
    home = Path(str(tmp_path)) / "home"
    (home / "Documents").mkdir(parents=True)
    (home / "Documents" / "probe.txt").write_text("ready")
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text(f"files:\n  home: {home}\n")
    mp.setattr(config_profile, "self_hosted", lambda: True)
    mp.setattr("sys.platform", "linux")
    app_options["own_work"] = {"engine_files"}
    rpc: Rpc = req.getfixturevalue("rpc")

    def ready() -> bool:
        try:
            rpc.call("mac_file.read", {"path": "~/Documents/probe.txt"})
            return True
        except RpcError:
            return False

    until(ready)
    return home, rpc


def test_write_file_with_engine_machine_id_on_linux(
    tmp_path: object,
    monkeypatch: object,
    app_options: dict[str, object],
    fake_openai: FakeOpenAI,
    request: object,
) -> None:
    from pathlib import Path

    home_obj, rpc = _setup_linux_engine(tmp_path, monkeypatch, app_options, request)
    home = Path(str(home_obj))

    start_run(
        fake_openai,
        rpc,
        "WriteFile",
        {
            "path": "~/Documents/notes.md",
            "content": "Line one.\nLine two.\n",
            "machineId": "engine",
        },
    )
    write_card = card_of(rpc.events_until_complete())
    decide(rpc, write_card, "approve")
    write_done = updates_until_settled(rpc)[-1]
    assert json.loads(write_done["body"]["action_result"])["machineId"] == "engine"
    assert (home / "Documents/notes.md").read_text() == "Line one.\nLine two.\n"


def test_edit_file_with_engine_machine_id_on_linux(
    tmp_path: object,
    monkeypatch: object,
    app_options: dict[str, object],
    fake_openai: FakeOpenAI,
    request: object,
) -> None:
    from pathlib import Path

    home_obj, rpc = _setup_linux_engine(tmp_path, monkeypatch, app_options, request)
    home = Path(str(home_obj))
    (home / "Documents/notes.md").write_text("Line one.\nLine two.\n")

    start_run(
        fake_openai,
        rpc,
        "EditFile",
        {
            "path": "~/Documents/notes.md",
            "old_string": "Line two.",
            "new_string": "Line two updated.",
            "machineId": "engine",
        },
    )
    edit_card = card_of(rpc.events_until_complete())
    decide(rpc, edit_card, "approve")
    edit_done = updates_until_settled(rpc)[-1]
    edit_result = json.loads(edit_done["body"]["action_result"])
    assert edit_result["machineId"] == "engine"
    assert edit_result["replaced"] == 1
    assert edit_result["trashed"] == ["~/Documents/notes.md"]
    assert (home / "Documents/notes.md").read_text() == "Line one.\nLine two updated.\n"
    assert (home / ".local/share/Trash/files/notes.md").read_text() == "Line one.\nLine two.\n"
