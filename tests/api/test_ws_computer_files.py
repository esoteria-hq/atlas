"""The file tools on the cloud computer's folders (`work/`, `downloads/`): read_file and
SearchFiles reach them once the profile has a cloud computer, and WriteFile and EditFile write in
them only then (without one, only the Notepad is written); saved/ stays read only. What the cloud
computer itself refuses reaches the model in its words."""

import json
from pathlib import Path

from atlas.tools.untrusted import FROM_OTHERS
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_results import result_item
from tests.api.tool_runs import permitted_capabilities, run_tool
from tests.fakes.documents import docx_with, word_contacts
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_vision_call
from tests.test_pictures import saved

LEADS = b"name,title\nPriya,VP Sales\nRaj,CTO"
FIXTURES = Path(__file__).parents[1] / "integrations" / "fixtures"


def test_writing_and_editing_are_offered_with_a_cloud_computer(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    name_cloud_computer()

    assert {"Read", "SearchFiles", "WriteFile", "EditFile"} <= set(
        permitted_capabilities(fake_openai, rpc)
    )


def test_without_a_cloud_computer_only_the_notepad_is_written(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    names = permitted_capabilities(fake_openai, rpc)
    called = run_tool(fake_openai, rpc, "WriteFile", {"path": "work/leads.csv", "content": "x"})
    patched = run_tool(
        fake_openai,
        rpc,
        "EditFile",
        {"path": "work/leads.csv", "old_string": "x", "new_string": "y"},
    )

    assert {"Read", "SearchFiles", "WriteFile", "EditFile"} <= set(names)
    refused = "Atlas has no cloud computer here, so the only folder it can write in is notepad/."
    assert called.result == patched.result == {"error": refused}


def test_read_file_reads_a_cloud_computer_files_lines(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/leads.csv", LEADS)

    called = run_tool(fake_openai, rpc, "Read", {"path": "work/leads.csv", "offset": 2})

    assert called.result == {
        "path": "work/leads.csv",
        "content": "2|Priya,VP Sales\n3|Raj,CTO",
        "total_lines": 3,
        "message": "Read lines 2–3 of 3 in work/leads.csv.",
        "untrusted": FROM_OTHERS,
    }
    (request,) = fake_cloud_computer.asked()
    assert request.path == "/files/lines"
    assert request.body == {
        "path": "work/leads.csv",
        "offset": 2,
        "limit": 2000,
        "session_id": called.session_id,
        "task_id": rpc.call("task.list", {"session_id": called.session_id})["tasks"][0]["id"],
        "epoch": 1,
        "trigger": "chat",
        # The chat's task folder, named from its title the first time it used the computer.
        "folder": "chats/Perform Read with these requested arguments",
    }


def test_a_negative_offset_reads_from_the_end_of_a_cloud_computer_file(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/leads.csv", LEADS)

    called = run_tool(fake_openai, rpc, "Read", {"path": "work/leads.csv", "offset": -1})

    assert called.result["content"] == "3|Raj,CTO"


def test_a_picture_on_the_cloud_computer_is_looked_at(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("downloads/chart.png", saved("PNG", (64, 48)))
    fake_openai.reply("A bar chart of Q3 pipeline by region", when=is_vision_call)

    called = run_tool(fake_openai, rpc, "Read", {"path": "downloads/chart.png"})

    assert called.result["picture"] == "A bar chart of Q3 pipeline by region"


def test_the_cloud_computers_full_path_names_the_same_file(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("downloads/report.csv", b"q3")

    called = run_tool(fake_openai, rpc, "Read", {"path": "/data/downloads/report.csv"})

    assert called.result["content"] == "1|q3"


def test_without_a_cloud_computer_only_saved_results_and_the_notepad_can_be_read(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    called = run_tool(fake_openai, rpc, "Read", {"path": "work/leads.csv"})

    assert called.result == {
        "error": "work/leads.csv isn't one of Atlas's files. Atlas has no cloud computer here, so"
        " its only files are in saved/ and notepad/."
    }
    assert fake_cloud_computer.asked() == []


def test_search_files_searches_the_cloud_computers_folders(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/leads.csv", LEADS)

    found = run_tool(
        fake_openai, rpc, "SearchFiles", {"pattern": "vp", "path": "work/", "context": 1}
    ).result

    assert found == {
        "pattern": "vp",
        "total": 1,
        "matches": [{"path": "work/leads.csv", "line": 2, "lines": "2:Priya,VP Sales"}],
        "message": "Found 1 match in work; showing 1–1.",
        "untrusted": FROM_OTHERS,
    }
    assert fake_cloud_computer.asked()[0].body["context"] == 1


def test_search_files_finds_the_cloud_computers_files_by_name(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("downloads/leads.csv", LEADS)
    fake_cloud_computer.file("downloads/report.pdf", b"%PDF")

    found = run_tool(
        fake_openai,
        rpc,
        "SearchFiles",
        {"pattern": "*.csv", "path": "downloads/", "target": "files"},
    ).result

    assert found["files"] == ["downloads/leads.csv"]


def test_write_file_makes_a_file_on_the_cloud_computer(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()

    called = run_tool(
        fake_openai, rpc, "WriteFile", {"path": "work/clean.py", "content": "print('hi')\n"}
    )

    assert called.result == {
        "path": "work/clean.py",
        "bytes": 12,
        "created": True,
        "message": "Made work/clean.py (12 bytes).",
    }
    assert called.step["summary"] == "Made work/clean.py (12 bytes)."


def test_what_the_cloud_computer_refuses_reaches_the_model(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    refusal = (
        "work/notes.md is already there, and Atlas never replaces a file it hasn't read as it is"
        " now: read it with Read first, or edit part of it with EditFile."
    )
    fake_cloud_computer.refuse_next("/files/write", 409, refusal)

    called = run_tool(fake_openai, rpc, "WriteFile", {"path": "work/notes.md", "content": "x"})

    assert called.result == {"error": refusal}
    assert called.step["ok"] is False


def test_a_file_another_chat_is_changing_is_refused_to_the_model_naming_that_chat(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    refusal = (
        "~/chats/Monday leads/leads.csv is being changed by the chat 'Monday leads'. Read it, "
        "wait until that chat is done, or write a copy under another name."
    )
    fake_cloud_computer.refuse_next("/files/patch", 409, refusal)

    called = run_tool(
        fake_openai,
        rpc,
        "EditFile",
        {"path": "~/chats/Monday leads/leads.csv", "old_string": "Acme", "new_string": "Globex"},
    )

    assert called.result == {"error": refusal}
    assert called.step["ok"] is False


def test_patch_edits_a_file_and_answers_the_diff(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/pitch.md", b"Our price is $40.")

    called = run_tool(
        fake_openai,
        rpc,
        "EditFile",
        {"path": "work/pitch.md", "old_string": "$40", "new_string": "$35"},
    )

    assert called.result["message"] == "Replaced 1 place in work/pitch.md."
    assert "-$40\n+$35" in called.result["diff"]
    assert fake_cloud_computer.asked()[0].body == {
        "path": "work/pitch.md",
        "old_string": "$40",
        "new_string": "$35",
        "replace_all": False,
        "session_id": called.session_id,
        "task_id": rpc.call("task.list", {"session_id": called.session_id})["tasks"][0]["id"],
        "epoch": 1,
        "trigger": "chat",
        "folder": "chats/Perform EditFile with these requested",
    }


def test_saved_results_are_never_written_or_edited(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    read_only = (
        "saved/ is read only: it keeps long results as they came. To change one, write a copy on"
        " the cloud computer."
    )

    written = run_tool(fake_openai, rpc, "WriteFile", {"path": "saved/x.txt", "content": "y"})
    patched = run_tool(
        fake_openai, rpc, "EditFile", {"path": "saved/x.txt", "old_string": "a", "new_string": "b"}
    )
    elsewhere = run_tool(fake_openai, rpc, "WriteFile", {"path": "/etc/hosts", "content": "y"})

    assert written.result == patched.result == {"error": read_only}
    assert elsewhere.result["error"].startswith("/etc/hosts isn't one of Atlas's files.")
    assert fake_cloud_computer.asked() == []


def test_a_path_climbing_out_of_a_folder_is_refused_before_asking(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()

    called = run_tool(fake_openai, rpc, "Read", {"path": "work/../browser-profile/Cookies"})

    assert called.result["error"].startswith("work/../browser-profile/Cookies isn't one of")
    assert fake_cloud_computer.asked() == []


def test_cloud_documents_are_extracted_before_line_pagination(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("downloads/partners.docx", word_contacts())
    result = run_tool(
        fake_openai, rpc, "Read", {"path": "downloads/partners.docx", "limit": 2}
    ).result
    assert "# Partner contacts" in result["content"]
    assert result["next_offset"] == 3
    later = run_tool(
        fake_openai, rpc, "Read", {"path": "downloads/partners.docx", "offset": 3}
    ).result
    assert "| Sara Lin | Northwind |" in later["content"]


def test_cloud_notebooks_and_email_files_read_as_their_words_and_web_pages_as_written(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    name_cloud_computer()
    for name in ("pipeline.ipynb", "tutanota-reply.msg", "pricing.html"):
        fake_cloud_computer.file(f"downloads/{name}", (FIXTURES / name).read_bytes())

    def read(name: str) -> str:
        return run_tool(fake_openai, rpc, "Read", {"path": f"downloads/{name}"}).result["content"]

    assert "|```python" in read("pipeline.ipynb")
    assert "|- serveimage.jpg (36 KB)" in read("tutanota-reply.msg")
    # A page Atlas works on is its markup, line by line, as the cloud computer gives it.
    assert "|    <h1>Pricing</h1>" in read("pricing.html")
    assert fake_cloud_computer.asked()[-1].path == "/files/lines"


def test_long_extracted_paragraphs_remain_readable_under_the_existing_output_cap(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file(
        "work/contract.docx",
        docx_with("Clause " * 6000 + "Middle term: Net 30" + " clause" * 2000),
    )
    fake_openai.reply(ToolCall("Read", {"path": "work/contract.docx"}, call_id="document"))
    fake_openai.reply("Read the first document page.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Read the contract")
    output = result_item(fake_openai, "document")["output"]
    assert "source_id=" not in output and not output.startswith("[Saved result")
    first = json.loads(output)
    assert len(first["content"]) <= 32_000
    assert "next_offset" in first
    rest = run_tool(
        fake_openai,
        rpc,
        "Read",
        {"path": "work/contract.docx", "offset": first["next_offset"]},
    ).result
    assert "Middle term: Net 30" in rest["content"]
