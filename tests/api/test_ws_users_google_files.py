"""The user's own Google files, which Drive shows Atlas only when Atlas made them or was given them
(`drive.file`): a Google Doc, Sheet or Slides file the user names by its link or id reads through
its own API; another of their files is refused with what Atlas can read instead, and isn't
attached; a search finds only what Drive shows Atlas and says so, as the tools' descriptions do;
and an account that granted all of Drive earlier keeps reading it."""

import json
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.harness import routine_reading
from atlas.integrations import google_catalogue
from atlas.integrations.google import GOOGLE_SCOPES
from atlas.tools.registry import definitions
from tests.api.action_decisions import commit
from tests.api.action_decisions import result as reviewed
from tests.api.google_accounts import connect_google
from tests.api.routine_tool_calls import READ_THE_SKILL
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_results import result_item
from tests.fakes.documents import pdf_with
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import GOOGLE_DOC, GOOGLE_SHEET, GOOGLE_SLIDES, DriveFile

type Json = dict[str, Any]

USER = "rowan@example.com"
PDF = "application/pdf"
ALL_OF_DRIVE = "https://www.googleapis.com/auth/drive.readonly"
CANT_OPEN = (
    "Google doesn't let Atlas open this file. Atlas reads any Google Doc, Sheet or Slides file by"
    " its link, and in Drive the files it made; for another file, ask the user to send it in this"
    " chat."
)

NOT_SHOWN = (
    "Google Drive doesn't show Atlas this file: it works only with the files it made in Drive."
    " Atlas reads a Google Doc, Sheet or Slides file the user names (ReadConnectedFile); to send"
    " one, put its link in the message."
)
NOT_FOUND = (
    "Google Drive has no file by this link or id that the user's account can open: it doesn't"
    " exist, or it isn't shared with them. Check the link with the user."
)


def run_tool(fake_openai: FakeOpenAI, rpc: Rpc, name: str, arguments: Json) -> Json:
    fake_openai.reply(ToolCall(name, arguments, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Look it up")
    result = json.loads(result_item(fake_openai, "call-1")["output"])
    if "approval_id" in result:
        return reviewed(commit(fake_openai, rpc, events))
    return result


def read(fake_openai: FakeOpenAI, rpc: Rpc, file_id: str) -> Json:
    return run_tool(fake_openai, rpc, "ReadConnectedFile", {"account": USER, "file_id": file_id})


def users_own(*files: DriveFile) -> list[DriveFile]:
    return [replace(found, given_to_atlas=False) for found in files]


@pytest.fixture
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    return connect_google(rpc, browser, fake_google, USER)


@pytest.mark.usefixtures("connected")
def test_the_users_own_google_doc_reads_by_its_link(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(USER).add(
        *users_own(DriveFile("plan-7", "Account plan", GOOGLE_DOC, text="Renewal: March 3."))
    )

    result = read(fake_openai, rpc, "https://docs.google.com/document/d/plan-7/edit?tab=t.0")

    assert (result["name"], result["type"]) == ("Account plan", "Google Doc")
    assert "Renewal: March 3." in result["text"]


@pytest.mark.usefixtures("connected")
def test_the_users_own_google_sheet_reads_by_its_id_as_csv(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    sheets = {"Q4": [["Plan", "Price"], ["Enterprise", "$40"]]}
    fake_google.drive(USER).add(
        *users_own(DriveFile("prices", "Price list", GOOGLE_SHEET, sheets=sheets))
    )

    result = read(fake_openai, rpc, "prices")

    assert (result["name"], result["type"]) == ("Price list", "Google Sheet")
    assert result["text"] == "Sheet: Q4\nPlan,Price\nEnterprise,$40"


@pytest.mark.usefixtures("connected")
def test_the_users_own_slides_read_by_their_link_slide_by_slide(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    deck = DriveFile(
        "pitch", "Pitch", GOOGLE_SLIDES, text="Northwind pilot\n\nPrice: $18,000", slides=2
    )
    fake_google.drive(USER).add(*users_own(deck))

    result = read(fake_openai, rpc, "https://docs.google.com/presentation/d/pitch/edit#slide=1")

    assert (result["name"], result["type"]) == ("Pitch", "Google Slides")
    assert result["text"] == "Slide 1\nNorthwind pilot\n\nSlide 2\nPrice: $18,000"


@pytest.mark.usefixtures("connected")
def test_another_of_the_users_own_files_is_refused_with_what_atlas_reads_instead(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    contract = DriveFile("contract", "Q3 contract.pdf", PDF, content=pdf_with("Net 30"))
    fake_google.drive(USER).add(*users_own(contract))

    result = read(fake_openai, rpc, "contract")

    assert result == {"error": CANT_OPEN}


@pytest.mark.usefixtures("connected")
def test_a_search_finds_only_what_drive_shows_atlas_and_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    made = DriveFile("made", "Acme proposal", GOOGLE_DOC)
    fake_google.drive(USER).add(made, *users_own(DriveFile("own", "Acme notes", GOOGLE_DOC)))

    result = run_tool(fake_openai, rpc, "SearchConnectedFiles", {"name": "Acme"})

    assert [found["file_id"] for found in result["files"]] == ["made"]
    assert result["message"] == (
        "Found 1 file. In Google Drive, Atlas finds only the files it made; it reads any other"
        " Google Doc, Sheet or Slides file by its file or spreadsheet ID or link (pass the ID or"
        " link directly to ReadConnectedFile or RunGoogleMethod)."
    )


def test_an_account_that_granted_all_of_drive_earlier_still_reads_its_own_files(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER, scopes=[*GOOGLE_SCOPES, ALL_OF_DRIVE])
    contract = DriveFile("contract", "Q3 contract.pdf", PDF, content=pdf_with("Net 30"))
    fake_google.drive(USER).add(*users_own(contract))

    found = run_tool(fake_openai, rpc, "SearchConnectedFiles", {"name": "contract"})
    result = read(fake_openai, rpc, "contract")

    assert [each["file_id"] for each in found["files"]] == ["contract"]
    assert found["message"] == "Found 1 file."
    assert "Net 30" in result["text"]


@pytest.mark.parametrize(
    "missing",
    ["gone", "https://drive.google.com/file/d/gone/view"],
)
def test_an_account_that_granted_all_of_drive_is_told_a_file_isnt_there_or_shared(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, missing: str
) -> None:
    connect_google(rpc, browser, fake_google, USER, scopes=[*GOOGLE_SCOPES, ALL_OF_DRIVE])

    result = read(fake_openai, rpc, missing)
    attached = run_tool(
        fake_openai,
        rpc,
        "email_send",
        {
            "to": ["priya@acme.com"],
            "subject": "Plan",
            "body": "Attached.",
            "attachments": [{"file_id": missing}],
        },
    )

    assert result == {"error": NOT_FOUND}
    assert attached == {"error": NOT_FOUND}
    assert fake_google.sent(USER) == []


@pytest.mark.usefixtures("connected")
def test_the_users_own_google_doc_is_refused_as_an_attachment_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(USER).add(
        *users_own(DriveFile("plan-7", "Account plan", GOOGLE_DOC, text="Renewal: March 3."))
    )

    result = run_tool(
        fake_openai,
        rpc,
        "email_send",
        {
            "to": ["priya@acme.com"],
            "subject": "Plan",
            "body": "Attached.",
            "attachments": [{"file_id": "plan-7"}],
        },
    )

    assert result == {"error": NOT_SHOWN}
    assert fake_google.sent(USER) == []


# Every account sees one of these texts, an account that granted all of Drive earlier among them,
# so each says what is true of both; a search's results and a refusal say which this account is.
MAY_SEE_ONLY = "Atlas may see only the files it made"


def test_what_every_account_is_told_of_drive_is_true_of_one_that_sees_all_of_it(
    rpc: Rpc,
) -> None:
    tools = {tool["name"]: tool["description"] for tool in definitions("chat")}
    [google] = [
        entry for entry in rpc.call("source.list")["catalogue"] if entry["provider"] == "google"
    ]
    [drive] = [product for product in google["details"] if product["product"] == "Drive"]
    told = {
        "search": tools["SearchConnectedFiles"],
        "read": tools["ReadConnectedFile"],
        "catalogue": google_catalogue.NOTES["drive"],
        "skill": (paths.bundled_skills_dir() / "using-google/references/workflows.md").read_text(),
        "routine": routine_reading.INSTRUCTIONS,
        "user": " ".join([*drive["events"], *drive["grants"]]),
    }

    assert {where: MAY_SEE_ONLY in text for where, text in told.items()} == dict.fromkeys(
        told, True
    )
    assert "any Google Doc, Sheet or Slides file by its link or id" in told["read"]
    # A Meet recording is a Drive file Atlas didn't make.
    assert "recordings" not in tools["SearchGoogleMethods"]
    assert google_catalogue.COMMENT_REFUSAL.startswith(
        "Atlas can't comment in this document: it comments only on the files it made."
    )


GOOGLE_HOSTS = ("www.googleapis.com", "docs.googleapis.com", "sheets.googleapis.com")
SLIDES = "slides.googleapis.com"


def asked(fake_google: FakeGoogle) -> list[str]:
    """Each request Atlas made of Drive, Docs, Sheets and Slides, as host and path."""
    return [
        f"{request.url.host}{request.url.path}"
        for request in fake_google.requests
        if request.url.host in (*GOOGLE_HOSTS, SLIDES)
    ]


@pytest.mark.usefixtures("connected")
def test_a_doc_drive_hides_is_read_through_docs_alone_once_docs_has_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(USER).add(
        *users_own(DriveFile("plan-7", "Account plan", GOOGLE_DOC, text="Renewal: March 3."))
    )

    result = read(fake_openai, rpc, "https://docs.google.com/document/d/plan-7/edit")

    assert "Renewal: March 3." in result["text"]
    assert asked(fake_google) == [
        "www.googleapis.com/drive/v3/files/plan-7",
        "docs.googleapis.com/v1/documents/plan-7",
        "docs.googleapis.com/v1/documents/plan-7",
    ]


def test_a_file_drive_doesnt_show_an_all_of_drive_account_is_asked_of_drive_alone(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER, scopes=[*GOOGLE_SCOPES, ALL_OF_DRIVE])

    result = read(fake_openai, rpc, "gone")

    assert result == {"error": NOT_FOUND}
    assert asked(fake_google) == ["www.googleapis.com/drive/v3/files/gone"]


@pytest.mark.usefixtures("connected")
def test_drive_saying_atlas_isnt_authorized_for_a_file_is_read_through_docs(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(USER).add(
        *users_own(DriveFile("plan-7", "Account plan", GOOGLE_DOC, text="Renewal: March 3."))
    )
    unauthorized = {
        "error": {
            "code": 403,
            "message": "The user has not granted the app 123 read access to the file plan-7.",
            "errors": [{"reason": "appNotAuthorizedToFile", "domain": "global"}],
        }
    }
    fake_google.answer("GET", "www.googleapis.com", "/drive/v3/files/plan-7", unauthorized, 403)

    result = read(fake_openai, rpc, "plan-7")

    assert "Renewal: March 3." in result["text"]


SERVICE_DISABLED = {
    "error": {
        "code": 403,
        "message": "Google Docs API has not been used in project 123 before or it is disabled.",
        "status": "PERMISSION_DENIED",
        "details": [
            {
                "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                "reason": "SERVICE_DISABLED",
                "domain": "googleapis.com",
            }
        ],
    }
}
PERMISSION_DENIED = {
    "error": {
        "code": 403,
        "message": "The caller does not have permission",
        "status": "PERMISSION_DENIED",
    }
}


@pytest.mark.usefixtures("connected")
@pytest.mark.parametrize(
    ("answer", "told"),
    [
        (
            SERVICE_DISABLED,
            "Google refused Atlas this file (403): Google Docs API has not been used in project"
            " 123 before or it is disabled.",
        ),
        (PERMISSION_DENIED, CANT_OPEN),
    ],
    ids=["api-off", "no-permission"],
)
def test_only_a_permission_refusal_from_docs_says_google_doesnt_let_atlas_open_the_file(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, answer: Json, told: str
) -> None:
    fake_google.drive(USER).add(*users_own(DriveFile("plan-7", "Account plan", GOOGLE_DOC)))
    fake_google.answer("GET", "docs.googleapis.com", "/v1/documents/plan-7", answer, 403)
    fake_google.answer("GET", "sheets.googleapis.com", "/v4/spreadsheets/plan-7", answer, 403)
    fake_google.answer("GET", SLIDES, "/v1/presentations/plan-7", answer, 403)

    result = read(fake_openai, rpc, "plan-7")

    assert result == {"error": told}


HIDDEN_FROM_ROUTINES = (
    "Google Drive tells Atlas of changes only to the files Atlas made in this account, so a routine"
    " can't start when plan-7 changes. Run it on a schedule instead, reading the file by its link"
    " each time."
)


def routine_on(connection_id: str, file_id: str) -> Json:
    return {
        "name": "Plan changed",
        "instruction": "Summarise what changed in the account plan.",
        "enabled": False,
        "trigger": {
            "kind": "event",
            "source": "google.drive",
            "connection_id": connection_id,
            "resource": file_id,
        },
    }


def test_a_routine_on_a_file_drive_hides_is_refused_as_it_would_never_start(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: str, fake_google: FakeGoogle
) -> None:
    fake_google.drive(USER).add(*users_own(DriveFile("plan-7", "Account plan", GOOGLE_DOC)))
    saved = routine_on(connected, "plan-7")

    with pytest.raises(RpcError) as refused:
        rpc.call("routine.save", saved)
    fake_openai.reply(READ_THE_SKILL)
    told = run_tool(
        fake_openai,
        rpc,
        "UpdateRoutine",
        {
            "action": "create",
            "name": saved["name"],
            "prompt": saved["instruction"],
            "enabled": False,
            "trigger": {"type": "event", **saved["trigger"]},
        },
    )

    assert refused.value.message == HIDDEN_FROM_ROUTINES
    assert told["error"] == HIDDEN_FROM_ROUTINES
    assert rpc.call("routine.list")["routines"] == []


def test_a_routine_on_a_file_an_all_of_drive_account_sees_is_not_refused_as_hidden(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    account = connect_google(rpc, browser, fake_google, USER, scopes=[*GOOGLE_SCOPES, ALL_OF_DRIVE])
    fake_google.drive(USER).add(*users_own(DriveFile("plan-7", "Account plan", GOOGLE_DOC)))

    try:
        rpc.call("routine.save", routine_on(account, "plan-7"))
    except RpcError as error:
        assert error.message != HIDDEN_FROM_ROUTINES
    assert not [r for r in fake_google.requests if r.url.path.endswith("/files/plan-7")]
