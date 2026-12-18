"""Google files and contacts in chat: finding and reading Drive files and email attachments as
text, attaching a file to an email card, and finding a contact on an account that granted
Contacts before Connect Google held it back."""

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.harness.vision import REP_PICTURE_INSTRUCTIONS
from atlas.tools.registry import definitions
from tests.api.config_file import write_config
from tests.api.google_accounts import connect_google
from tests.api.prompt_lists import catalog_tools
from tests.api.rpc import Rpc
from tests.api.tool_results import result_item
from tests.fakes.clock import MovableClock
from tests.fakes.documents import (
    docx_with,
    encrypted_pdf_with,
    joined,
    pdf_with,
    pptx_with,
    scan_with,
    structured_deck,
    word_contacts,
    xls_with,
    xlsx_with,
)
from tests.fakes.fake_google import EARLIER_SCOPES, FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.google_data import GOOGLE_DOC, GOOGLE_SHEET, GOOGLE_SLIDES, DriveFile, Mail, Person
from tests.fakes.side_calls import is_vision_call

type Json = dict[str, Any]

REP = "rowan@example.com"  # allow-word: rep
PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
FIXTURES = Path(__file__).parents[1] / "integrations" / "fixtures"


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    return connect_google(rpc, browser, fake_google, REP)


@pytest.fixture
def connected_earlier(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, connected: str
) -> str:
    """The account `connected` made, connected again as before Connect Google held Contacts back:
    Google's contacts reach Atlas only from such an account."""
    [account] = rpc.call("connection.list")["connections"]
    return connect_google(rpc, browser, fake_google, account["address"], scopes=EARLIER_SCOPES)


def offered_tools(fake_openai: FakeOpenAI, rpc: Rpc) -> set[str]:
    fake_openai.reply("Hello")
    rpc.submit(rpc.call("session.create")["session_id"], "Hi")
    return catalog_tools(prompt_sent(fake_openai.requests[-1]))


def run_tool(
    fake_openai: FakeOpenAI, rpc: Rpc, name: str, arguments: Json
) -> tuple[Json, list[Json]]:
    fake_openai.reply(ToolCall(name, arguments, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Look it up")
    item = result_item(fake_openai, "call-1")
    result = json.loads(item["output"])
    if "approval_id" in result:
        from tests.api.action_decisions import commit
        from tests.api.action_decisions import result as reviewed_result

        result = reviewed_result(commit(fake_openai, rpc, events))
    return result, events


def test_files_search_turns_its_fields_into_a_drive_search_and_labels_each_file(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(REP).add(DriveFile("d1", "Acme pricing", GOOGLE_SHEET))

    result, _ = run_tool(
        fake_openai,
        rpc,
        "SearchConnectedFiles",
        {"words": "enterprise", "name": "Acme", "type": "spreadsheet"},
    )

    assert fake_google.drive(REP).queries == [
        "trashed = false and name contains 'Acme' and fullText contains 'enterprise' and"
        f" (mimeType = '{GOOGLE_SHEET}' or mimeType = '{XLSX}' or"
        " mimeType = 'application/vnd.ms-excel')"
    ]
    assert result["files"] == [
        {
            "account": REP,
            "file_id": "d1",
            "name": "Acme pricing",
            "type": "Google Sheet",
            "modified": "2026-10-08T12:00:00.000Z",
            "owner": REP,
            "link": "https://drive.google.com/file/d/d1/view",
        }
    ]
    assert result["message"].startswith("Found 1 file.")


def test_a_search_inside_files_takes_drives_best_matches_and_one_by_name_its_newest(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(REP).add(DriveFile("d1", "Acme pricing", GOOGLE_SHEET))

    by_words, _ = run_tool(fake_openai, rpc, "SearchConnectedFiles", {"words": "enterprise"})
    by_name, _ = run_tool(fake_openai, rpc, "SearchConnectedFiles", {"name": "Acme"})

    assert fake_google.drive(REP).orders == ["", "modifiedTime desc"]
    assert [found["file_id"] for found in by_words["files"]] == ["d1"]
    assert [found["file_id"] for found in by_name["files"]] == ["d1"]


def test_a_name_search_matches_from_the_start_of_a_names_words_and_the_model_is_told_so(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(REP).add(
        DriveFile("d1", "Q4Pipeline review", GOOGLE_DOC),
        DriveFile("d2", "Q4 Pipeline", GOOGLE_SHEET),
    )

    result, _ = run_tool(fake_openai, rpc, "SearchConnectedFiles", {"name": "Pipeline"})

    assert [found["file_id"] for found in result["files"]] == ["d2"]
    search = next(t for t in definitions("chat") if t["name"] == "SearchConnectedFiles")
    told = search["parameters"]["properties"]["name"]["description"]
    assert "Pipeline" in told and "Q4Pipeline" in told and "words" in told


def test_a_quote_in_search_words_cant_break_the_drive_query(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    run_tool(fake_openai, rpc, "SearchConnectedFiles", {"name": "Priya's deck"})

    assert fake_google.drive(REP).queries == ["trashed = false and name contains 'Priya\\'s deck'"]


def test_a_google_doc_reads_as_its_text(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(REP).add(DriveFile("d1", "Acme notes", GOOGLE_DOC, text="Budget: $40k."))

    result, _ = run_tool(fake_openai, rpc, "ReadConnectedFile", {"account": REP, "file_id": "d1"})

    assert (result["name"], result["type"], result["text"]) == (
        "Acme notes",
        "Google Doc",
        "Budget: $40k.",
    )


def test_a_google_sheet_reads_as_csv_per_sheet_or_one_sheet_when_asked(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    sheets = {"Q4": [["Plan", "Price"], ["Enterprise", "$40"]], "Q3": [["Plan"], ["Team"]]}
    fake_google.drive(REP).add(DriveFile("d1", "Acme pricing", GOOGLE_SHEET, sheets=sheets))

    whole, _ = run_tool(fake_openai, rpc, "ReadConnectedFile", {"account": REP, "file_id": "d1"})
    one, _ = run_tool(
        fake_openai, rpc, "ReadConnectedFile", {"account": REP, "file_id": "d1", "sheet": "Q3"}
    )

    assert whole["text"] == "Sheet: Q4\nPlan,Price\nEnterprise,$40\n\nSheet: Q3\nPlan\nTeam"
    assert one["text"] == "Sheet: Q3\nPlan\nTeam"


def test_reading_one_sheet_lists_the_workbooks_other_tabs(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    account = "rowan@example.com"
    sheets = {
        "Pending Invoices": [["Vendor", "Amount"], ["Acme", "500"]],
        "Blocked Vendors": [["Vendor", "Reason"], ["ShadowPeak", "Fraud hold"]],
    }
    fake_google.drive(account).add(
        DriveFile("ss_inv_tracker", "Invoice Tracker", GOOGLE_SHEET, sheets=sheets)
    )
    fake_google.drive(account).add(
        DriveFile("ss_single", "Single Tab", GOOGLE_SHEET, sheets={"Only": [["A"], ["1"]]})
    )

    one, _ = run_tool(
        fake_openai,
        rpc,
        "ReadConnectedFile",
        {"account": account, "file_id": "ss_inv_tracker", "sheet": "Pending Invoices"},
    )
    single, _ = run_tool(
        fake_openai,
        rpc,
        "ReadConnectedFile",
        {"account": account, "file_id": "ss_single", "sheet": "Only"},
    )

    assert one["text"] == "Sheet: Pending Invoices\nVendor,Amount\nAcme,500"
    assert one["sheets"] == ["Pending Invoices", "Blocked Vendors"]
    assert "Blocked Vendors" in one["message"]
    assert "other sheets" not in single["message"]


@pytest.mark.parametrize(
    ("mime_type", "content"),
    [
        (PDF, pdf_with("Enterprise price is $40 per seat")),
        (DOCX, docx_with("Terms", "Enterprise price is $40 per seat")),
        (
            XLSX,
            xlsx_with({"Prices": [["Plan", "Price"], ["Enterprise price is $40 per seat", 40]]}),
        ),
        (PPTX, pptx_with("Enterprise price is $40 per seat")),
    ],
    # Office files are zips stamped with the time they're built, so xdist's workers need fixed
    # names.
    ids=["pdf", "docx", "xlsx", "pptx"],
)
def test_pdf_and_office_files_read_as_text(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, mime_type: str, content: bytes
) -> None:
    fake_google.drive(REP).add(DriveFile("d1", "Acme terms", mime_type, content=content))

    result, _ = run_tool(fake_openai, rpc, "ReadConnectedFile", {"account": REP, "file_id": "d1"})

    assert "Enterprise price is $40 per seat" in result["text"]


@pytest.mark.parametrize(
    ("name", "mime_type", "words"),
    [
        # Drive names a notebook made in Colab by Colab's own type.
        ("pipeline.ipynb", "application/vnd.google.colaboratory", "```python\nimport pandas"),
        ("renewal.eml", "message/rfc822", "Subject: Northwind renewal — terms"),
        ("tutanota-reply.msg", "application/vnd.ms-outlook", "- serveimage.jpg (36 KB)"),
        ("deploy.yaml", "application/octet-stream", "name: northwind-trial"),
    ],
    ids=["notebook", "eml", "msg", "yaml"],
)
def test_notebooks_email_files_and_data_read_as_their_words(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    name: str,
    mime_type: str,
    words: str,
) -> None:
    content = (FIXTURES / name).read_bytes()
    fake_google.drive(REP).add(DriveFile("d1", name, mime_type, content=content))

    result, _ = run_tool(fake_openai, rpc, "ReadConnectedFile", {"account": REP, "file_id": "d1"})

    assert words in result["text"]


def test_a_file_atlas_cant_read_as_text_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(REP).add(DriveFile("d1", "logo.png", "image/png", content=b"\x89PNG"))

    result, _ = run_tool(fake_openai, rpc, "ReadConnectedFile", {"account": REP, "file_id": "d1"})

    assert result == {"error": "Atlas can't read logo.png (image/png) as text."}


def test_a_long_file_comes_back_as_its_start_and_end_and_is_saved_whole(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    clauses = "\n".join(f"Clause {n}: the buyer pays within 30 days." for n in range(2_000))
    fake_google.drive(REP).add(DriveFile("d1", "Contract", GOOGLE_DOC, text=clauses))

    result, _ = run_tool(fake_openai, rpc, "ReadConnectedFile", {"account": REP, "file_id": "d1"})

    assert len(result["text"]) < 30_100
    assert result["text"].startswith("Clause 0:")
    assert result["text"].endswith("Clause 1999: the buyer pays within 30 days.")
    assert "[… lines " in result["text"]
    assert result["saved_as"].startswith("saved/contract-d1-")
    assert result["note"].startswith("This is the start and end of a long text")
    assert result["message"] == (
        "Read Contract. It is long, so its start and end are here; for a sheet, read one with"
        " sheet."
    )


def test_an_email_attachment_reads_as_text(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    contract = pdf_with("Signed by Priya Rao")
    fake_google.mailbox(REP).add(
        Mail(
            "t1",
            "Priya <priya@acme.com>",
            "Contract",
            text="Attached.",
            attachments=[("contract.pdf", len(contract))],
            files={"contract.pdf": contract},
        )
    )
    thread, _ = run_tool(fake_openai, rpc, "ReadEmailThread", {"account": REP, "thread_id": "t1"})
    message = thread["messages"][0]
    attachment = message["attachments"][0]

    result, _ = run_tool(
        fake_openai,
        rpc,
        "ReadConnectedFile",
        {
            "account": REP,
            "message_id": message["message_id"],
            "attachment_id": attachment["attachment_id"],
        },
    )

    assert attachment["name"] == "contract.pdf"
    assert "Signed by Priya Rao" in result["text"]


def test_requested_email_attaches_the_drive_file(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    contents = pdf_with("Contract terms")
    fake_google.drive(REP).add(DriveFile("contract", "Contract.pdf", PDF, content=contents))
    result, events = run_tool(
        fake_openai,
        rpc,
        "email_send",
        {
            "to": ["priya@acme.com"],
            "subject": "Contract",
            "body": "Attached.",
            "attachments": [{"file_id": "contract"}],
        },
    )
    assert result["message"].startswith("Done:")
    assert any(e["type"] == "approval.request" for e in events)
    [sent] = fake_google.sent(REP)
    attached = {part.get_filename(): part.get_content() for part in sent.message.iter_attachments()}
    assert attached == {"Contract.pdf": contents}


def test_a_new_google_connection_isnt_offered_find_contacts(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    assert "FindContacts" not in offered_tools(fake_openai, rpc)


def test_find_contacts_on_a_new_google_connection_asks_for_microsoft_not_google(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    result, _ = run_tool(fake_openai, rpc, "FindContacts", {"query": "priya"})

    assert "connect Microsoft on the Connectors page" in result["error"]
    assert "Google" not in result["error"]


def test_find_contacts_naming_no_account_looks_in_the_second_account_that_has_them(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    older = "older@example.com"
    connect_google(rpc, browser, fake_google, older, scopes=EARLIER_SCOPES)
    fake_google.contacts(older).append(Person("Priya Rao", ["priya@acme.com"]))

    result, _ = run_tool(fake_openai, rpc, "FindContacts", {"query": "priya"})

    assert [(c["account"], c["name"]) for c in result["contacts"]] == [(older, "Priya Rao")]
    assert "problems" not in result


@pytest.mark.usefixtures("connected_earlier")
def test_an_account_connected_with_contacts_earlier_is_still_offered_find_contacts(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    assert "FindContacts" in offered_tools(fake_openai, rpc)


@pytest.mark.usefixtures("connected_earlier")
def test_contacts_find_looks_in_contacts_people_emailed_and_the_directory(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.contacts(REP).extend(
        [
            Person("Priya Rao", ["priya@acme.com"], ["+1 555 0100"], "Acme", "CFO"),
            Person("Priya S", ["priya.s@globex.com"], source="other"),
            Person("Priyanka Iyer", ["priyanka@example.com"], source="directory"),
            Person("Raj", ["raj@acme.com"]),
        ]
    )

    result, _ = run_tool(fake_openai, rpc, "FindContacts", {"query": "priya"})

    assert result["contacts"] == [
        {
            "account": REP,
            "name": "Priya Rao",
            "emails": ["priya@acme.com"],
            "phones": ["+1 555 0100"],
            "organization": "Acme",
            "title": "CFO",
            "source": "contacts",
        },
        {
            "account": REP,
            "name": "Priya S",
            "emails": ["priya.s@globex.com"],
            "phones": [],
            "organization": "",
            "title": "",
            "source": "emailed",
        },
        {
            "account": REP,
            "name": "Priyanka Iyer",
            "emails": ["priyanka@example.com"],
            "phones": [],
            "organization": "",
            "title": "",
            "source": "directory",
        },
    ]


@pytest.mark.usefixtures("connected_earlier")
def test_contacts_find_warms_googles_search_up_once_before_its_first_search(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.contacts(REP).append(Person("Priya Rao", ["priya@acme.com"]))

    first, _ = run_tool(fake_openai, rpc, "FindContacts", {"query": "priya"})
    again, _ = run_tool(fake_openai, rpc, "FindContacts", {"query": "priya"})

    assert [c["name"] for c in first["contacts"]] == ["Priya Rao"]
    assert [c["name"] for c in again["contacts"]] == ["Priya Rao"]
    warm_ups = [
        call.url.path
        for call in fake_google.calls("people.googleapis.com")
        if call.url.params.get("query") == ""
    ]
    assert warm_ups == ["/v1/people:searchContacts", "/v1/otherContacts:search"]


@pytest.mark.usefixtures("connected_earlier")
def test_contacts_find_warms_googles_search_up_again_once_the_last_warm_up_is_old(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    run_tool(fake_openai, rpc, "FindContacts", {"query": "priya"})
    fake_google.contacts(REP).append(Person("Priya Rao", ["priya@acme.com"]))

    soon, _ = run_tool(fake_openai, rpc, "FindContacts", {"query": "priya"})
    clock.now += timedelta(minutes=10)
    later, _ = run_tool(fake_openai, rpc, "FindContacts", {"query": "priya"})

    assert soon["contacts"] == []
    assert [c["name"] for c in later["contacts"]] == ["Priya Rao"]


@pytest.mark.usefixtures("connected_earlier")
def test_a_contacts_source_google_refuses_is_named_not_shown_as_no_one(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.contacts(REP).append(Person("Priya Rao", ["priya@acme.com"]))
    fake_google.people(REP).refuse("other", 403, "insufficientPermissions")

    result, _ = run_tool(fake_openai, rpc, "FindContacts", {"query": "priya"})

    assert [c["name"] for c in result["contacts"]] == ["Priya Rao"]
    assert result["problems"] == [
        f"{REP}: people emailed: The user didn't allow Atlas this in Google."
    ]


@pytest.mark.usefixtures("connected_earlier")
def test_an_account_google_says_has_no_directory_is_not_asked_for_one_again(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.contacts(REP).append(Person("Priya Rao", ["priya@acme.com"]))
    # A personal Google account has no directory; Google refuses its search as a bad request.
    fake_google.people(REP).refuse("directory", 400, "failedPrecondition")

    first, _ = run_tool(fake_openai, rpc, "FindContacts", {"query": "priya"})
    again, _ = run_tool(fake_openai, rpc, "FindContacts", {"query": "raj"})

    assert [c["name"] for c in first["contacts"]] == ["Priya Rao"]
    assert first.get("problems", []) == again.get("problems", []) == []
    directory = [
        call
        for call in fake_google.calls("people.googleapis.com")
        if call.url.path == "/v1/people:searchDirectoryPeople"
    ]
    assert len(directory) == 1


def test_word_headings_and_table_cells_reach_the_agent(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(REP).add(DriveFile("d1", "Partners.docx", DOCX, content=word_contacts()))

    result, _ = run_tool(fake_openai, rpc, "ReadConnectedFile", {"file_id": "d1"})

    assert "# Partner contacts" in result["text"]
    assert "| Sara Lin | Northwind |" in result["text"]


def test_slide_tables_groups_notes_and_chart_values_reach_the_agent(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(REP).add(DriveFile("d1", "Partners.pptx", PPTX, content=structured_deck()))

    result, _ = run_tool(fake_openai, rpc, "ReadConnectedFile", {"file_id": "d1"})

    for fact in (
        "Sara Lin",
        "Northwind",
        "reports to Ola Berg",
        "Northwind CFO",
        "Partner pipeline",
        "42",
    ):
        assert fact in result["text"]


def test_a_file_over_the_parser_input_limit_is_refused_and_next_file_still_reads(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    write_config("file_reading:\n  input_mb: 0.01\n")
    fake_google.drive(REP).add(
        DriveFile("big", "large.docx", DOCX, content=docx_with("Sara Lin")),
        DriveFile("small", "notes.txt", "text/plain", content=b"Call Sara Lin"),
    )
    result, _ = run_tool(fake_openai, rpc, "ReadConnectedFile", {"file_id": "big"})
    assert "input limit" in result["error"]
    next_result, _ = run_tool(fake_openai, rpc, "ReadConnectedFile", {"file_id": "small"})
    assert next_result["text"] == "Call Sara Lin"


def test_legacy_excel_rows_reach_the_agent(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    content = xls_with({"Partners": [["Name", "Company"], ["Sara Lin", "Northwind"]]})
    fake_google.drive(REP).add(
        DriveFile("d1", "partners.xls", "application/octet-stream", content=content)
    )
    result, _ = run_tool(fake_openai, rpc, "ReadConnectedFile", {"file_id": "d1"})
    assert result["text"] == "Sheet: Partners\nName,Company\nSara Lin,Northwind"


def test_google_slides_exports_supported_contents_instead_of_flat_text(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(REP).add(
        DriveFile(
            "d1", "Partners", GOOGLE_SLIDES, text="Flat slide title", content=structured_deck()
        )
    )
    result, _ = run_tool(fake_openai, rpc, "ReadConnectedFile", {"file_id": "d1"})
    assert "Sara Lin reports to Ola Berg" in result["text"]
    assert "Ola Berg is the Northwind CFO" in result["text"]


def test_google_doc_uses_its_markdown_export_and_marks_plain_text_fallback(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(REP).add(
        DriveFile(
            "structured",
            "Partners",
            GOOGLE_DOC,
            text="Flat title",
            exports={
                "text/markdown": b"# Partners\n\n| Name | Company |\n"
                b"| --- | --- |\n| Sara Lin | Northwind |"
            },
        ),
        DriveFile(
            "fallback",
            "Old document",
            GOOGLE_DOC,
            text="Call Sara Lin",
            exports={"text/markdown": None},
        ),
    )
    result, _ = run_tool(fake_openai, rpc, "ReadConnectedFile", {"file_id": "structured"})
    assert result["text"].startswith("# Partners")
    assert "| Sara Lin | Northwind |" in result["text"]
    fallback, _ = run_tool(fake_openai, rpc, "ReadConnectedFile", {"file_id": "fallback"})
    assert fallback["text"].startswith("[Incomplete file reading:")
    assert "Call Sara Lin" in fallback["text"]


def test_compose_reads_the_same_slide_content_as_chat(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(REP).add(DriveFile("d1", "Partners.pptx", PPTX, content=structured_deck()))
    fake_openai.reply(ToolCall("ReadConnectedFile", {"file_id": "d1"}, call_id="read-deck"))
    fake_openai.reply("Draft from the partner deck.")
    rpc.call("compose.submit", {"instruction": "Draft from Partners.pptx", "screen": {}})
    rpc.events_until_complete()
    result = result_item(fake_openai, "read-deck")
    assert "Sara Lin reports to Ola Berg" in json.loads(result["output"])["text"]


@pytest.mark.parametrize(
    "settings, content, phrase",
    [
        ("expanded_mb: 0.01", docx_with("Sara Lin"), "expanded"),
        ("member_mb: 0.01", docx_with("Sara Lin"), "member limit"),
        ("package_entries: 1", docx_with("Sara Lin"), "entry limit"),
        ("output_mb: 0.0001", docx_with("Sara Lin " * 100), "output limit"),
        ("timeout_seconds: 0.001", docx_with("Sara Lin"), "time limit"),
        ("input_mb: 50", b"broken Office data", "couldn't read"),
    ],
    ids=["expansion", "member", "entries", "output", "deadline", "malformed"],
)
def test_parser_limits_and_bad_office_files_have_useful_errors(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    settings: str,
    content: bytes,
    phrase: str,
) -> None:
    write_config("file_reading:\n  " + settings + "\n")
    fake_google.drive(REP).add(DriveFile("d1", "bad.docx", DOCX, content=content))
    result, _ = run_tool(fake_openai, rpc, "ReadConnectedFile", {"file_id": "d1"})
    assert phrase in result["error"]


def test_a_drive_pdfs_scanned_pages_are_read_by_looking_and_its_text_pages_as_text(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    mixed = joined(pdf_with("Order from Sara Lin"), scan_with("Signed"), pdf_with(""))
    fake_google.drive(REP).add(DriveFile("d1", "order.pdf", PDF, content=mixed))
    fake_openai.reply("Signed: Sara Lin", when=is_vision_call)
    fake_openai.reply("The page is blank.", when=is_vision_call)
    result, _ = run_tool(fake_openai, rpc, "ReadConnectedFile", {"file_id": "d1", "pages": "1-2"})

    assert result["text"] == (
        "Order from Sara Lin\n\n[Page 2, read from a picture of the page]\nSigned: Sara Lin"
    )
    assert result["message"] == (
        "Read order.pdf. These are pages 1–2 of 3. 1 scanned page read by looking at it."
    )
    (look,) = [body for body in fake_openai.side_requests if is_vision_call(body)]
    assert prompt_sent(look) == REP_PICTURE_INSTRUCTIONS


def test_an_uncached_formula_is_unknown_and_a_real_zero_is_preserved(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
) -> None:
    data = xlsx_with({"Revenue": [["Total", "Actual"], ["=1+2", 0]]})
    fake_google.drive(REP).add(DriveFile("d1", "Revenue.xlsx", XLSX, content=data))
    result, _ = run_tool(fake_openai, rpc, "ReadConnectedFile", {"file_id": "d1"})
    assert result["text"].startswith("[Incomplete file reading:")
    assert "[formula value unavailable],0" in result["text"]


def test_an_encrypted_pdf_is_refused_with_a_reason(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
) -> None:
    fake_google.drive(REP).add(
        DriveFile("d1", "secret.pdf", PDF, content=encrypted_pdf_with("Secret"))
    )
    result, _ = run_tool(fake_openai, rpc, "ReadConnectedFile", {"file_id": "d1"})
    assert "encrypted PDFs" in result["error"]
