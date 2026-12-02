"""A file on the rep's Mac goes to an email, Slack, a text or an edit: CopyToCloudComputer takes it
from the Mac its machineId names over the device line and uploads it onto the cloud computer,
where Shell, Read and the attachment and document tools take it by path
(.scratch/mac-files/issues/06-mac-files-go-elsewhere-and-get-edited.md)."""

import base64
import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from atlas.tools.toolsets import tools_in
from tests.api.cloud_computers import name_cloud_computer
from tests.api.fake_mac import FakeMac, mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import card_of, decide, updates_until_settled
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

PATH = "~/Desktop/Acme one-pager.pdf"
COPY = {"computer_path": PATH, "machineId": "mac-1"}


def serve(mac: FakeMac, content: bytes) -> None:
    mac.answer(
        mac.next_ask(),
        {
            "path": PATH,
            "data": base64.b64encode(content).decode(),
            "size": len(content),
            "end": True,
            "fingerprint": hashlib.sha256(content).hexdigest(),
            "changed": 1_791_460_800.0,
        },
    )


@pytest.mark.parametrize("older_release", [False, True])
def test_a_mac_file_is_uploaded_into_the_uploads_folder_for_other_tools(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    older_release: bool,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.before_the_home_folder = older_release
    content = bytes(range(256)) * 20_000
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "CopyToCloudComputer", COPY)
        serve(mac, content)
        events = rpc.events_until_complete()

    brought = tool_output(fake_openai)
    expected = "work/Acme one-pager.pdf" if older_release else "~/uploads/Acme one-pager.pdf"
    assert brought["path"] == expected
    assert fake_cloud_computer.content(expected) == content
    uploads = [r for r in fake_cloud_computer.requests if r.path == "/files/upload"]
    assert len([r for r in uploads if "folder" not in r.body or not older_release]) == 2
    assert "DraftExternalMessage's attachments" in brought["message"]
    assert events[-1]["payload"]["status"] == "complete"


def test_a_name_already_in_the_uploads_folder_gets_a_number(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("~/uploads/Acme one-pager.pdf", b"an older copy")
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "CopyToCloudComputer", COPY)
        serve(mac, b"the Mac's copy")
        rpc.events_until_complete()

    assert tool_output(fake_openai)["path"] == "~/uploads/Acme one-pager (1).pdf"
    assert fake_cloud_computer.content("~/uploads/Acme one-pager (1).pdf") == b"the Mac's copy"
    assert fake_cloud_computer.content("~/uploads/Acme one-pager.pdf") == b"an older copy"


def test_it_lands_at_the_cloud_path_asked_for(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(
            fake_openai, rpc, "CopyToCloudComputer", {**COPY, "cloud_path": "~/deals/acme.pdf"}
        )
        serve(mac, b"the one-pager")
        rpc.events_until_complete()

    assert tool_output(fake_openai)["path"] == "~/deals/acme.pdf"
    assert fake_cloud_computer.content("~/deals/acme.pdf") == b"the one-pager"


def test_a_call_by_the_old_name_and_its_path_still_copies(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "mac_file_to_cloud_computer", {"path": PATH})
        serve(mac, b"the one-pager")
        rpc.events_until_complete()

    assert tool_output(fake_openai)["path"] == "~/uploads/Acme one-pager.pdf"


def test_without_a_cloud_computer_it_isnt_offered(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    start_run(fake_openai, rpc, "CopyToCloudComputer", COPY)
    rpc.events_until_complete()

    assert "does not exist" in tool_output(fake_openai)["error"]


def test_compose_never_carries_mac_files_elsewhere() -> None:
    assert "CopyToCloudComputer" not in tools_in("compose")


def test_a_file_brought_over_goes_back_to_the_mac_over_the_original(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_openai.reply(ToolCall("CopyToCloudComputer", COPY, call_id="call-0"))
    save_back = {
        "cloud_path": "~/uploads/Acme one-pager.pdf",
        "computer_path": "~/Desktop/",
        "replace": True,
        "machineId": "mac-1",
    }
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "CopyFromCloudComputer", save_back)
        serve(mac, b"the one-pager")
        card = card_of(rpc.events_until_complete())
        decide(rpc, card, "approve")
        write = mac.next_ask()
        mac.answer(write, {"path": PATH, "trashed": [PATH]})
        done = updates_until_settled(rpc)[-1]

    assert write["method"] == "files.write"
    assert write["params"]["path"] == PATH
    assert write["params"]["replace"] is True
    assert base64.b64decode(write["params"]["data"]) == b"the one-pager"
    assert "went to the Trash" in json.loads(done["action_result"])["message"]
