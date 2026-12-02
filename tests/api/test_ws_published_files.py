"""Published task files remain usable after their chat and cloud execution are gone."""

import base64
import json
from contextlib import closing
from pathlib import Path

import pytest

from atlas.harness.prompt_text import CHAT_FILE_CARDS, DRIVE_FILES
from atlas.store.db import connect
from tests.api.cloud_computers import name_cloud_computer
from tests.api.discussion_prompts import discussion_prompt
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

# Files named on MEDIA lines, as a chat without SendToUser names them; a chat that talks
# through SendToUser attaches them instead
# (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


FIXTURES = Path(__file__).parents[1] / "integrations" / "fixtures"


def test_published_file_survives_chat_deletion_without_cloud_reads(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/numbers.csv", b"name,total\nAtlas,42\n")
    called = run_tool(fake_openai, rpc, "PublishFile", {"path": "work/numbers.csv"})
    assert "file" in called.result, called.result
    file = called.result["file"]
    assert file["name"] == "numbers.csv"
    rpc.call("session.delete", {"session_id": called.session_id})
    before = len(fake_cloud_computer.requests)
    listed = rpc.call("artifact.list")["files"]
    assert [f["id"] for f in listed] == [file["id"]]
    read = rpc.call("artifact.read", {"id": file["id"]})
    assert base64.b64decode(read["data"]) == b"name,total\nAtlas,42\n"
    assert read["eof"] is True
    # Chat deletion may stop and release its run after returning. Only that exact task's cleanup
    # may contact the cloud computer; every file read must still stay local.
    assert all(
        request.path in {"/browser/release", "/tasks/stop"}
        and request.body.get("session_id") == called.session_id
        and request.body.get("task_id") == file["task_id"]
        for request in fake_cloud_computer.requests[before:]
    ), fake_cloud_computer.requests[before:]


def test_published_file_chunks_are_bounded_and_explicit_deletion_removes_access(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/notes.txt", b"first second")
    file = run_tool(fake_openai, rpc, "PublishFile", {"path": "work/notes.txt"}).result["file"]
    first = rpc.call("artifact.read", {"id": file["id"], "limit": 5})
    assert base64.b64decode(first["data"]) == b"first"
    assert first["next_offset"] == 5 and first["eof"] is False
    last = rpc.call("artifact.read", {"id": file["id"], "offset": 5})
    assert base64.b64decode(last["data"]) == b" second"
    assert last["eof"] is True
    assert rpc.call("artifact.delete", {"id": file["id"]})["deleted"] is True
    assert rpc.call("artifact.get", {"id": file["id"]})["file"] is None
    assert rpc.call("artifact.list")["used_bytes"] == 0


def test_full_published_storage_preserves_the_existing_download(
    isolated_home: Path, fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    with (isolated_home / "config.yaml").open("a") as stream:
        stream.write("\ncloud_capabilities:\n  published_bytes: 10\n")
    fake_cloud_computer.file("work/keep.txt", b"saved")
    kept = run_tool(fake_openai, rpc, "PublishFile", {"path": "work/keep.txt"}).result["file"]
    fake_cloud_computer.file("work/extra.txt", b"too much")
    refused = run_tool(fake_openai, rpc, "PublishFile", {"path": "work/extra.txt"})
    assert "storage is full" in refused.result["error"]
    assert [f["id"] for f in rpc.call("artifact.list")["files"]] == [kept["id"]]
    assert base64.b64decode(rpc.call("artifact.read", {"id": kept["id"]})["data"]) == b"saved"


def test_office_preview_reads_document_words_without_waking_cloud(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    import io

    import docx

    document = docx.Document()
    document.add_paragraph("Quarterly revenue: 42")
    content = io.BytesIO()
    document.save(content)
    name_cloud_computer()
    fake_cloud_computer.file("work/report.docx", content.getvalue())
    file = run_tool(fake_openai, rpc, "PublishFile", {"path": "work/report.docx"}).result["file"]
    before = len(fake_cloud_computer.requests)
    assert rpc.call("artifact.text", {"id": file["id"]}) == {
        "content": "Quarterly revenue: 42",
        "truncated": False,
    }
    assert len(fake_cloud_computer.requests) == before


@pytest.mark.parametrize(
    ("name", "words"),
    [
        # A computer's guess names TypeScript an MPEG transport stream.
        ("pricing.ts", "export const SEAT_PRICE"),
        ("pipeline.ipynb", "```python\nimport pandas as pd"),
        ("renewal.eml", "Subject: Northwind renewal — terms"),
        ("tutanota-reply.msg", "- serveimage.jpg (36 KB)"),
    ],
    ids=["typescript", "notebook", "eml", "msg"],
)
def test_code_notebooks_and_email_files_preview_as_their_words(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    name: str,
    words: str,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file(f"work/{name}", (FIXTURES / name).read_bytes())
    file = run_tool(fake_openai, rpc, "PublishFile", {"path": f"work/{name}"}).result["file"]

    assert file["kind"] == "text"
    assert words in rpc.call("artifact.text", {"id": file["id"]})["content"]


def test_a_published_file_says_where_on_the_cloud_computer_it_came_from(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/numbers.csv", b"name,total\n")
    run_tool(fake_openai, rpc, "PublishFile", {"path": "work/numbers.csv"})

    [listed] = rpc.call("artifact.list")["files"]

    assert listed["source_path"] == "work/numbers.csv"


def test_an_office_file_is_published_with_a_pdf_copy_of_its_pages(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    # The first chat on a cloud computer with no old folders: its first ask (the write) sends the
    # move list, which moves none of its folders, so its work/ is in its task folder.
    name_cloud_computer()
    # What LibreOffice leaves behind once it has converted the deck, run in the chat's folder.
    fake_cloud_computer.file(
        "~/chats/Make the deck/.atlas-previews/Acme deck.pdf", b"%PDF-1.7 pages"
    )
    fake_openai.reply(ToolCall("WriteFile", {"path": "work/Acme deck.pptx", "content": "slides"}))
    fake_openai.reply(ToolCall("PublishFile", {"path": "work/Acme deck.pptx"}))
    fake_openai.reply("Published.")

    rpc.submit(rpc.call("session.create")["session_id"], "Make the deck")

    runs = [r.body for r in fake_cloud_computer.requests if r.path == "/terminal/run"]
    assert len(runs) == 1 and "--convert-to pdf" in runs[0]["command"]
    # LibreOffice 7.4, the cloud computer's, refuses a `--` before the file and converts nothing.
    assert " -- " not in runs[0]["command"]
    assert runs[0]["folder"] == "chats/Make the deck"
    # A new chat's work/ is in its task folder, where the command starts: nothing is uploaded.
    assert runs[0]["command"].endswith(" './work/Acme deck.pptx'")
    assert not [r for r in fake_cloud_computer.requests if r.path == "/files/upload"]
    [deck] = rpc.call("artifact.list")["files"]
    assert deck["name"] == "Acme deck.pptx"
    pages = rpc.call("artifact.preview", {"id": deck["id"]})
    assert base64.b64decode(pages["data"]) == b"%PDF-1.7 pages"
    assert pages["eof"] is True


def test_an_old_tasks_office_file_gets_a_pdf_copy_from_where_the_move_put_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    # The task had old folders, which its first ask's move list moved (~/earlier/<title>/), as
    # the answer says: only the cloud computer's file routes read work/ there for the task, and
    # nothing is at the chat folder's work/ for a command to convert.
    fake_cloud_computer.old_task_folders = True
    fake_cloud_computer.file("work/Acme deck.pptx", b"old slides")
    fake_cloud_computer.file("~/chats/Old deck/.atlas-previews/Acme deck.pdf", b"%PDF old")
    fake_openai.reply(ToolCall("PublishFile", {"path": "work/Acme deck.pptx"}))
    fake_openai.reply("Published.")

    rpc.submit(rpc.call("session.create")["session_id"], "Old deck")

    [run] = [r.body for r in fake_cloud_computer.requests if r.path == "/terminal/run"]
    assert "work/" not in run["command"]
    [deck] = rpc.call("artifact.list")["files"]
    _converts_the_published_bytes(fake_cloud_computer, run["command"], deck["id"])
    assert fake_cloud_computer.content("work/Acme deck.pptx") == b"old slides"
    # The same command removes the copy it converted, done or not, leaving only the PDF.
    assert fake_cloud_computer.content(f".atlas-previews/{deck['id']}/Acme deck.pptx") is None
    pages = rpc.call("artifact.preview", {"id": deck["id"]})
    assert base64.b64decode(pages["data"]) == b"%PDF old"


def test_an_office_file_gets_its_pdf_copy_from_the_published_bytes_until_the_move_is_answered(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    # Without the move-in's answer the engine can't know whether the task's work/ moved, so it
    # converts the published bytes, which are the same file wherever it is.
    name_cloud_computer()
    fake_cloud_computer.refuse_next("/home/move-in", 503, "The cloud computer is starting.")
    fake_cloud_computer.file("~/chats/Make the deck/.atlas-previews/Acme deck.pdf", b"%PDF")
    fake_openai.reply(ToolCall("WriteFile", {"path": "work/Acme deck.pptx", "content": "slides"}))
    fake_openai.reply(ToolCall("PublishFile", {"path": "work/Acme deck.pptx"}))
    fake_openai.reply("Published.")

    rpc.submit(rpc.call("session.create")["session_id"], "Make the deck")

    [run] = [r.body for r in fake_cloud_computer.requests if r.path == "/terminal/run"]
    [deck] = rpc.call("artifact.list")["files"]
    _converts_the_published_bytes(fake_cloud_computer, run["command"], deck["id"])


def test_an_old_tasks_upload_is_removed_when_its_conversion_gets_no_answer(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    # A command that times out is stopped before its own `rm` runs, so the copy goes by another.
    name_cloud_computer()
    fake_cloud_computer.old_task_folders = True
    fake_cloud_computer.file("work/Acme deck.pptx", b"old slides")
    fake_cloud_computer.times_out_next("/terminal/run")
    fake_openai.reply(ToolCall("PublishFile", {"path": "work/Acme deck.pptx"}))
    fake_openai.reply("Published.")

    rpc.submit(rpc.call("session.create")["session_id"], "Old deck")

    [deck] = rpc.call("artifact.list")["files"]
    assert fake_cloud_computer.content(f".atlas-previews/{deck['id']}/Acme deck.pptx") is None
    assert fake_cloud_computer.content("work/Acme deck.pptx") == b"old slides"


def _converts_the_published_bytes(
    fake_cloud_computer: FakeCloudComputer, command: str, file_id: str
) -> None:
    """The command converts the copy of the published bytes the engine put in the task folder's
    previews, so it reads the same file wherever the cloud computer found it."""
    copy = f".atlas-previews/{file_id}/Acme deck.pptx"
    assert f" './{copy}';" in command
    uploads = [r.body for r in fake_cloud_computer.requests if r.path == "/files/upload"]
    assert [body["path"] for body in uploads] == [copy]
    published = fake_cloud_computer.content("work/Acme deck.pptx")
    assert base64.b64decode(uploads[0]["content_base64"]) == published


@pytest.mark.parametrize(
    ("named", "converted"),
    [
        ("Acme deck.pptx", "./Acme deck.pptx"),
        ("~/chats/Make the deck/Acme deck.pptx", "./Acme deck.pptx"),
        ("~/Acme/Acme deck.pptx", "./../../Acme/Acme deck.pptx"),
    ],
    ids=["task-folder-relative", "in-the-task-folder", "elsewhere-in-the-home-folder"],
)
def test_an_office_file_in_the_home_folder_gets_a_pdf_copy_in_its_task_folder(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    named: str,
    converted: str,
) -> None:
    name_cloud_computer()
    # The fake answers a path as the engine sends it; the cloud computer reads one relative to
    # the task folder sent with it.
    fake_cloud_computer.file(named, b"slides")
    fake_cloud_computer.file("~/chats/Make the deck/.atlas-previews/Acme deck.pdf", b"%PDF pages")
    fake_openai.reply(ToolCall("PublishFile", {"path": named}))
    fake_openai.reply("Published.")

    rpc.submit(rpc.call("session.create")["session_id"], "Make the deck")

    [run] = [r.body for r in fake_cloud_computer.requests if r.path == "/terminal/run"]
    assert run["folder"] == "chats/Make the deck"
    assert run["command"].endswith(f" '{converted}'")
    [deck] = rpc.call("artifact.list")["files"]
    pages = rpc.call("artifact.preview", {"id": deck["id"]})
    assert base64.b64decode(pages["data"]) == b"%PDF pages"


def test_an_office_file_whose_copy_fails_is_still_published_and_says_why_in_the_log(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    caplog: pytest.LogCaptureFixture,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/plan.docx", b"words")

    called = run_tool(fake_openai, rpc, "PublishFile", {"path": "work/plan.docx"})

    assert called.result["file"]["name"] == "plan.docx"
    assert [f["name"] for f in rpc.call("artifact.list")["files"]] == ["plan.docx"]
    assert "plan.docx has no PDF copy" in caplog.text


def test_a_file_atlas_names_on_a_media_line_is_published_when_the_run_ends(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/Acme proposal.pdf", b"%PDF proposal")
    fake_cloud_computer.file("work/sample.pdf", b"%PDF sample")
    fake_openai.reply(
        "The proposal is ready.\n\nMEDIA:work/Acme proposal.pdf\nMEDIA:work/missing.pdf\n\n"
        "```\nMEDIA:work/sample.pdf\n```"
    )
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "Make the Acme proposal as a PDF")

    assert events[-1]["payload"]["status"] == "complete"
    files = rpc.call("artifact.list", {"session_id": session_id})["files"]
    assert [(f["name"], f["source_path"]) for f in files] == [
        ("Acme proposal.pdf", "work/Acme proposal.pdf")
    ]


def test_a_file_in_a_projects_moved_folder_named_on_a_media_line_is_the_cloud_computers(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    with closing(connect()) as database:
        database.executemany(
            "INSERT INTO projects (id, name, created_at) VALUES (?, ?, 1.0)",
            [("p-acme", "Acme pilot"), ("p-q3", "Q3 (2)"), ("p-downloads", "Downloads")],
        )
        database.commit()
    # The cloud computer had a `downloads` of its own, so that Project moved to `Downloads (1)`.
    fake_cloud_computer.moved_folders = {"p-downloads": "Downloads (1)"}
    before = rpc.call("artifact.list")
    fake_openai.reply(ToolCall("WriteFile", {"path": "leads.csv", "content": "Acme"}))
    fake_openai.reply("Done.")
    rpc.submit(rpc.call("session.create")["session_id"], "Build a lead list")
    fake_cloud_computer.file("~/Acme pilot/plan.pdf", b"%PDF plan")
    fake_cloud_computer.file("~/Q3 (2)/notes.pdf", b"%PDF notes")
    fake_cloud_computer.file("~/Downloads (1)/q3.pdf", b"%PDF q3")
    fake_cloud_computer.file("~/Downloads/report.pdf", b"%PDF the Mac's")
    fake_cloud_computer.file("~/Work/deck.pdf", b"%PDF not this one")
    fake_openai.reply(
        "Here.\n\nMEDIA:~/Acme pilot/plan.pdf\nMEDIA:~/Q3 (2)/notes.pdf\n"
        "MEDIA:~/Downloads (1)/q3.pdf\nMEDIA:~/Downloads/report.pdf\nMEDIA:~/Work/deck.pdf"
    )
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Find the Acme plan")

    # Before moving in, no folder of the home folder's top is a moved Project's.
    assert before["home_projects"] == []
    listed = rpc.call("artifact.list", {"session_id": session_id})
    # The desktop tells these folders from the Mac's by the same names.
    assert listed["home_projects"] == ["Acme pilot", "Downloads (1)", "Q3 (2)"]
    assert sorted(f["source_path"] for f in listed["files"]) == [
        "~/Acme pilot/plan.pdf",
        "~/Downloads (1)/q3.pdf",
        "~/Q3 (2)/notes.pdf",
    ]


def test_a_media_line_for_a_file_already_published_publishes_nothing_more(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/numbers.csv", b"name,total\n")
    fake_openai.reply(ToolCall("PublishFile", {"path": "work/numbers.csv"}, call_id="c1"))
    fake_openai.reply("Here it is.\n\nMEDIA:work/numbers.csv")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Publish work/numbers.csv for me")

    assert len(rpc.call("artifact.list")["files"]) == 1


def test_a_discussions_prompt_says_to_name_each_published_file_on_a_media_line(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    name_cloud_computer()

    instructions = discussion_prompt(fake_openai, rpc)
    assert CHAT_FILE_CARDS in instructions
    assert "MEDIA:" in CHAT_FILE_CARDS and "PublishFile" in CHAT_FILE_CARDS


def test_without_a_cloud_computer_a_discussions_prompt_says_nothing_of_media_lines(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    assert CHAT_FILE_CARDS not in discussion_prompt(fake_openai, rpc)


def test_a_discussions_prompt_says_once_that_a_sheet_doc_or_deck_goes_to_the_users_drive(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    without = discussion_prompt(fake_openai, rpc)
    name_cloud_computer()
    with_computer = discussion_prompt(fake_openai, rpc)
    assert without.count(DRIVE_FILES) == with_computer.count(DRIVE_FILES) == 1
    assert "stays in Atlas" in DRIVE_FILES and "save_to_drive" in DRIVE_FILES


def test_a_file_named_in_another_spelling_is_the_file_already_published(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("./work/numbers.csv", b"name,total\n")
    fake_cloud_computer.file("work/numbers.csv", b"name,total\n")
    fake_openai.reply(ToolCall("PublishFile", {"path": "./work/numbers.csv"}, call_id="c1"))
    fake_openai.reply("Here it is.\n\nMEDIA:/data/tasks/" + "a" * 64 + "/work/numbers.csv")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Publish work/numbers.csv for me")

    [published] = rpc.call("artifact.list")["files"]
    assert published["source_path"] == "work/numbers.csv"


def test_a_media_line_retyping_a_published_files_name_publishes_nothing_more(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    # Seen 2026-10-20: Atlas published work/ABM_Prospecting_Phase1_Checkpoint.xlsx and named
    # MEDIA:work/ABMProspectingPhase1Checkpoint.xlsx; the engine then tried to publish that path.
    name_cloud_computer()
    fake_cloud_computer.file("work/ABM_Checkpoint.csv", b"name,total\n")
    fake_openai.reply(ToolCall("PublishFile", {"path": "work/ABM_Checkpoint.csv"}, call_id="c1"))
    fake_openai.reply("Here it is.\n\nMEDIA:work/ABMCheckpoint.csv")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Publish work/ABM_Checkpoint.csv for me")

    assert len(rpc.call("artifact.list")["files"]) == 1
    assert not [
        request
        for request in fake_cloud_computer.requests
        if "ABMCheckpoint" in json.dumps(request.body)
    ]
