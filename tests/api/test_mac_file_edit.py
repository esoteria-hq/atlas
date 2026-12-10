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

    result = json.loads(done["action_result"])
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

    result = json.loads(done["action_result"])
    assert result["machineId"] == "mac-1"
    assert result["replaced"] == 1
    assert result["trashed"] == ["~/Work/plan.md"]
    with closing(connect()) as db:
        receipts = device_receipts.known(db, "mac-1", "mac_files", "~/Work/plan.md")
    assert [row["kind"] for row in receipts] == ["files.patch"]
