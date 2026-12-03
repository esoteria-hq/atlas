"""Any file Atlas can reach is a working file: a file the rep sent in this chat or a file Atlas
made is edited into a new file (the rep's own never changes), saved to the Mac or Drive as an
ordinary edit at the rep's word (replacing one still waits for Apply), or copied into the cloud
computer's work folder where code runs
(.scratch/working-files/issues/03-any-file-gets-edited-saved-or-copied-to-the-cloud-computer.md)."""

import base64
import hashlib
import io
import json
from typing import Any

import docx
import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.tools.toolsets import tools_in
from tests.api.cloud_computers import name_cloud_computer
from tests.api.fake_mac import mac_on_the_line
from tests.api.google_accounts import connect_google
from tests.api.message_uploads import upload
from tests.api.rpc import Rpc
from tests.api.test_action_review import save_card_of_atlas_own_work
from tests.api.test_mac_file_save import sent, take_chunks
from tests.api.test_ws_approvals import card_of, decide, updates_until_settled
from tests.api.test_ws_message_files import first_user_content
from tests.api.tool_runs import run_tool, tool_output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import DriveFile

# Made files are looked at before they may go to the drive.
pytestmark = pytest.mark.usefixtures("pages_look_fine")

type Json = dict[str, Any]

ACCOUNT = "rowan@example.com"
PRICES = b"Plan,Price\nTeam,4200\nEnterprise,42000\n"
MB = 1024 * 1024
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def word(*paragraphs: str) -> bytes:
    document = docx.Document()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    saved = io.BytesIO()
    document.save(saved)
    return saved.getvalue()


def paragraphs(content: bytes) -> list[str]:
    return [p.text for p in docx.Document(io.BytesIO(content)).paragraphs]


def submit(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    session_id: str,
    tool: str,
    arguments: Json,
    *files: str,
    call_id: str = "call-1",
) -> None:
    """The rep's message in `session_id`, carrying `files`, in a run where the model calls `tool`
    with `arguments` once, as `call_id`; the run's events are still to read."""
    fake_openai.reply(ToolCall(tool, arguments, call_id=call_id))
    fake_openai.reply("Done.")
    params = {
        "session_id": session_id,
        "text": f"Do this with {tool}: {json.dumps(arguments)}",
        "file_ids": [*files],
    }
    assert rpc.call("prompt.submit", params)["status"] == "streaming"


def ask(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    session_id: str,
    tool: str,
    arguments: Json,
    *files: str,
    call_id: str = "call-1",
) -> list[Json]:
    """`submit`, then the run's events once it is done."""
    submit(fake_openai, rpc, session_id, tool, arguments, *files, call_id=call_id)
    return rpc.events_until_complete(session_id=session_id)


def no_card(events: list[Json]) -> bool:
    return not any(event["type"] == "approval.request" for event in events)


def test_a_file_the_user_sent_is_copied_into_the_uploads_folder(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    session = rpc.call("session.create")["session_id"]
    prices = upload(rpc, session, "prices.csv", PRICES, "text/csv", chunk=16)

    events = ask(
        fake_openai,
        rpc,
        session,
        "CopyToCloudComputer",
        {"from": {"message_file_id": prices}},
        prices,
    )

    copied = tool_output(fake_openai, "call-1")
    assert (copied["path"], copied["size"]) == ("~/uploads/prices.csv", len(PRICES))
    assert fake_cloud_computer.content("~/uploads/prices.csv") == PRICES
    assert no_card(events)


def test_a_name_already_in_the_uploads_folder_gets_a_number(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("~/uploads/prices.csv", b"last week's prices")
    session = rpc.call("session.create")["session_id"]
    prices = upload(rpc, session, "prices.csv", PRICES, "text/csv", chunk=16)

    # By the copy's old name, which is CopyToCloudComputer's from for a file the user sent.
    ask(fake_openai, rpc, session, "copy_to_cloud_computer", {"message_file_id": prices}, prices)

    assert tool_output(fake_openai, "call-1")["path"] == "~/uploads/prices (1).csv"
    assert fake_cloud_computer.content("~/uploads/prices (1).csv") == PRICES
    assert fake_cloud_computer.content("~/uploads/prices.csv") == b"last week's prices"


def test_a_file_over_100_mb_is_refused_before_it_is_downloaded(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    name_cloud_computer()
    connect_google(rpc, browser, fake_google, ACCOUNT)
    video = DriveFile("call", "Acme call.mp4", "video/mp4", content=bytes(101 * MB))
    fake_google.drive(ACCOUNT).add(video)
    session = rpc.call("session.create")["session_id"]

    # By the copy's old name, which is DownloadFile's for a file in Drive.
    ask(fake_openai, rpc, session, "copy_to_cloud_computer", {"file_id": "call"})

    said = tool_output(fake_openai, "call-1")["error"]
    assert said == "Acme call.mp4 is 101 MB, more than the 100 MB Atlas takes here."
    assert not any(r.url.params.get("alt") == "media" for r in fake_google.requests)
    assert not any(r.path == "/files/upload" for r in fake_cloud_computer.requests)


def test_only_chat_copies_files_to_the_cloud_computer() -> None:
    assert {"CopyToCloudComputer", "DownloadFile"} <= set(tools_in("chat"))
    assert not {"CopyToCloudComputer", "DownloadFile"} & set(tools_in("compose"))


def test_without_a_cloud_computer_there_is_nothing_to_copy_to(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    prices = upload(rpc, session, "prices.csv", PRICES, "text/csv", chunk=16)

    ask(
        fake_openai,
        rpc,
        session,
        "CopyToCloudComputer",
        {"from": {"message_file_id": prices}},
        prices,
    )

    assert "does not exist" in tool_output(fake_openai, "call-1")["error"]


def test_a_word_file_the_rep_sent_is_edited_into_a_new_file_and_theirs_never_changes(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    theirs = word("Price: 100", "Terms stay unchanged.")
    proposal = upload(rpc, session, "proposal.docx", theirs, DOCX, chunk=4096)
    edit = {
        "name": "proposal (discounted).docx",
        "source": {"message_file_id": proposal},
        "replacements": {"Price: 100": "Price: 90"},
    }

    ask(fake_openai, rpc, session, "WriteDocument", edit, proposal)

    made = tool_output(fake_openai, "call-1")["file"]
    assert made["name"] == "proposal (discounted).docx"
    content = base64.b64decode(rpc.call("artifact.read", {"id": made["id"]})["data"])
    assert paragraphs(content) == ["Price: 90", "Terms stay unchanged."]
    kept = rpc.call("message_file.read", {"session_id": session, "file_id": proposal})
    assert base64.b64decode(kept["data"]) == theirs
    assert kept["digest"] == hashlib.sha256(theirs).hexdigest()


def test_a_file_sent_in_another_chat_is_never_edited(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    elsewhere = rpc.call("session.create")["session_id"]
    proposal = upload(rpc, elsewhere, "proposal.docx", word("Price: 100"), DOCX, chunk=4096)
    edit: Json = {
        "name": "proposal.docx",
        "source": {"message_file_id": proposal},
        "replacements": {"Price: 100": "Price: 90"},
    }

    ask(fake_openai, rpc, rpc.call("session.create")["session_id"], "WriteDocument", edit)

    said = tool_output(fake_openai, "call-1")["error"]
    assert said.startswith(f"No file '{proposal}' was sent in this chat")
    assert rpc.call("artifact.list")["files"] == []


def make_proposal(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, bytes]:
    """A one-page proposal for Acme, made by WriteDocument: its published id and bytes."""
    made = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {"name": "Acme proposal.pdf", "blocks": [{"text": "Annual contract: 42000."}]},
    ).result["file"]
    return made["id"], base64.b64decode(rpc.call("artifact.read", {"id": made["id"]})["data"])


def test_a_file_atlas_made_is_saved_to_the_mac_at_the_reps_word(
    client: TestClient, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    proposal, content = make_proposal(fake_openai, rpc)
    session = rpc.call("session.create")["session_id"]
    arguments = {
        "from": {"published_id": proposal},
        "computer_path": "~/Work/Acme/",
        "machineId": "mac-1",
    }
    with mac_on_the_line(client, "mac_files") as mac:
        submit(fake_openai, rpc, session, "CopyFromCloudComputer", arguments)
        asks = take_chunks(mac, saved_as="~/Work/Acme/Acme proposal.pdf")
        events = rpc.events_until_complete(session_id=session)

    assert {ask["params"]["path"] for ask in asks} == {"~/Work/Acme/Acme proposal.pdf"}
    assert sent(asks) == content
    assert tool_output(fake_openai, "call-1")["status"] == "sent"
    assert no_card(events)


def test_replacing_a_mac_file_with_one_the_rep_sent_waits_for_apply(
    client: TestClient, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    prices = upload(rpc, session, "prices.csv", PRICES, "text/csv", chunk=16)
    arguments = {
        "from": {"message_file_id": prices},
        "computer_path": "~/Work/",
        "replace": True,
        "machineId": "mac-1",
    }
    with mac_on_the_line(client, "mac_files") as mac:
        card = card_of(ask(fake_openai, rpc, session, "CopyFromCloudComputer", arguments, prices))
        lines = {line["label"]: line["value"] for line in card["tool_action"]["lines"]}
        assert lines["To"] == "~/Work/prices.csv"
        assert lines["From"] == "A file you sent"
        decide(rpc, card, "approve")
        asks = take_chunks(mac, saved_as="~/Work/prices.csv", trashed=["~/Work/prices.csv"])
        assert updates_until_settled(rpc)[-1]["status"] == "sent"

    assert asks[0]["params"]["replace"] is True
    assert sent(asks) == PRICES


def test_a_file_atlas_made_is_put_in_the_reps_drive_at_their_word(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, ACCOUNT)
    proposal, content = make_proposal(fake_openai, rpc)
    session = rpc.call("session.create")["session_id"]

    events = ask(fake_openai, rpc, session, "UploadFile", {"from": {"published_id": proposal}})

    [placed] = fake_google.drive(ACCOUNT).files
    assert (placed.name, placed.content) == ("Acme proposal.pdf", content)
    assert tool_output(fake_openai, "call-1")["link"].endswith(f"/d/{placed.file_id}/view")
    assert no_card(events)


def test_a_file_the_rep_sent_is_put_in_their_drive_under_the_name_asked(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, ACCOUNT)
    session = rpc.call("session.create")["session_id"]
    prices = upload(rpc, session, "prices.csv", PRICES, "text/csv", chunk=16)
    arguments = {"from": {"message_file_id": prices}, "name": "Acme prices.csv"}

    events = ask(fake_openai, rpc, session, "UploadFile", arguments, prices)

    [placed] = fake_google.drive(ACCOUNT).files
    assert (placed.name, placed.content) == ("Acme prices.csv", PRICES)
    assert no_card(events)


def test_a_file_that_changed_since_a_drive_card_puts_nothing_in_the_drive(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, ACCOUNT)
    sheet = {
        "name": "Acme prices.xlsx",
        "save_to_drive": True,
        "sheets": [{"name": "Prices", "rows": [["Plan", 100]]}],
    }
    card = save_card_of_atlas_own_work(fake_openai, rpc, sheet)
    # The file itself, not its preview pages.
    [made] = [file for file in paths.published_dir().iterdir() if not file.suffix]
    made.write_bytes(bytes(len(made.read_bytes())))
    fake_openai.reply("Nothing went into the drive.")

    decide(rpc, card, "approve")
    done = updates_until_settled(rpc)[-1]

    assert (done["status"], done["problem"]) == (
        "failed",
        "Acme prices.xlsx changed since the card was made.",
    )
    assert fake_google.drive(ACCOUNT).files == []


def told(fake_openai: FakeOpenAI) -> str:
    """What the model read of the rep's message."""
    content: str | list[Json] = first_user_content(fake_openai.requests[0])
    if isinstance(content, str):
        return content
    return "".join(part.get("text", "") for part in content)


def test_the_reps_message_names_each_files_id_and_where_it_works(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    name_cloud_computer()
    session = rpc.call("session.create")["session_id"]
    prices = upload(rpc, session, "prices.csv", PRICES, "text/csv", chunk=16)
    fake_openai.reply("Got it.")

    rpc.call("prompt.submit", {"session_id": session, "text": "Prices", "file_ids": [prices]})
    rpc.events_until_complete()

    note = told(fake_openai)
    assert f"prices.csv (CSV, 1 KB, message_file_id {prices})" in note
    assert "anywhere a file is taken" in note
    assert "The user's original never changes" in note
    assert "CopyToCloudComputer puts it where code runs" in note
    # The main instructions say a supplied file can't widen permissions; the note doesn't repeat it.
    assert "The user's original never changes.]" in note
    assert "widen your permissions" not in note


def test_without_a_cloud_computer_the_message_offers_no_copy(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    prices = upload(rpc, session, "prices.csv", PRICES, "text/csv", chunk=16)
    fake_openai.reply("Got it.")

    rpc.call("prompt.submit", {"session_id": session, "text": "Prices", "file_ids": [prices]})
    rpc.events_until_complete()

    assert "anywhere a file is taken" in told(fake_openai)
    assert "CopyToCloudComputer" not in told(fake_openai)
