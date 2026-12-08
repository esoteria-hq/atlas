"""Any Google product: SearchGoogleMethods finds the method in the shipped catalogue,
RunGoogleMethod reads at once and proposes any change as a card showing the exact request; some
things Atlas never does."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.integrations.google import PRODUCTS
from tests.api.google_accounts import connect_google, sign_in
from tests.api.rpc import Rpc
from tests.api.tool_results import result_item
from tests.fakes.fake_google import EARLIER_SCOPES, FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

type Json = dict[str, Any]

USER = "rowan@example.com"


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    return connect_google(rpc, browser, fake_google, USER, scopes=EARLIER_SCOPES)


def connect_anew(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, connected: str) -> None:
    rpc.call("connection.remove", {"connection_id": connected})
    connect_google(rpc, browser, fake_google, USER)


def run_tool(
    fake_openai: FakeOpenAI, rpc: Rpc, name: str, arguments: Json
) -> tuple[Json, list[Json]]:
    fake_openai.reply(ToolCall(name, arguments, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Do it in Google")
    item = result_item(fake_openai, "call-1")
    result = json.loads(item["output"])
    if "approval_id" in result:
        from tests.api.action_decisions import commit
        from tests.api.action_decisions import result as reviewed_result

        result = reviewed_result(commit(fake_openai, rpc, events))
    return result, events


def search(fake_openai: FakeOpenAI, rpc: Rpc, query: str) -> list[str]:
    result, _ = run_tool(fake_openai, rpc, "SearchGoogleMethods", {"query": query})
    return [method["id"] for method in result["methods"]]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("Meet transcripts", "meet.conferenceRecords.transcripts.list"),
        ("Sheets formatting", "sheets.spreadsheets.batchUpdate"),
        ("add a task", "tasks.tasks.insert"),
        ("Forms responses", "forms.forms.responses.list"),
        ("share a file", "drive.permissions.create"),
    ],
)
def test_search_finds_the_method_for_what_the_rep_wants(
    fake_openai: FakeOpenAI, rpc: Rpc, query: str, expected: str
) -> None:
    assert expected in search(fake_openai, rpc, query)[:3]


def test_a_found_method_says_how_to_call_it(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    result, _ = run_tool(fake_openai, rpc, "SearchGoogleMethods", {"query": "add a task"})

    method = next(m for m in result["methods"] if m["id"] == "tasks.tasks.insert")
    assert method["http_method"] == "POST"
    assert method["runs_at_once"] is False
    assert "tasklist" in method["parameters"]
    assert "required" in method["parameters"]["tasklist"]
    assert "title" in method["body"]


def test_deleting_and_forwarding_are_never_offered(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    found = search(fake_openai, rpc, "delete email message thread forwarding filter delegate")

    assert found
    assert not [m for m in found if "delete" in m.lower() or ".settings." in m]


def test_google_chat_is_never_offered(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    found = search(fake_openai, rpc, "Chat spaces messages send a message in a space")
    result, _ = run_tool(fake_openai, rpc, "RunGoogleMethod", {"method": "chat.spaces.list"})

    assert found
    assert not [method for method in found if method.startswith("chat.")]
    assert result == {"error": "No method 'chat.spaces.list'. Find it with SearchGoogleMethods."}


def test_a_read_runs_at_once_and_its_answer_comes_back(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    transcripts = {"transcripts": [{"name": "conferenceRecords/c1/transcripts/t1"}]}
    fake_google.answer(
        "GET", "meet.googleapis.com", "/v2/conferenceRecords/c1/transcripts", transcripts
    )

    result, events = run_tool(
        fake_openai,
        rpc,
        "RunGoogleMethod",
        {
            "method": "meet.conferenceRecords.transcripts.list",
            "parameters": {"parent": "conferenceRecords/c1", "pageSize": 5},
        },
    )

    assert result["response"] == transcripts
    [call] = fake_google.calls("meet.googleapis.com")
    assert call.url.params["pageSize"] == "5"
    assert call.headers["authorization"].startswith("Bearer google-access-")
    assert "approval.request" not in [e["type"] for e in events]


def test_a_long_answer_comes_back_as_its_start_and_end_and_is_saved_whole(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    entries = [{"name": f"conferenceRecords/c1/transcripts/t1/entries/{n}"} for n in range(2_000)]
    fake_google.answer(
        "GET", "meet.googleapis.com", "/v2/conferenceRecords/c1/transcripts", {"entries": entries}
    )

    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunGoogleMethod",
        {
            "method": "meet.conferenceRecords.transcripts.list",
            "parameters": {"parent": "conferenceRecords/c1"},
        },
    )

    assert "response" not in result
    cut = result["response_cut"]
    assert cut.startswith('{\n "entries": [\n  {\n   "name": "conferenceRecords/c1/')
    assert cut.endswith("]\n}")
    assert len(cut) <= 30_100
    assert result["saved_as"].startswith("saved/meet-conferencerecords-transcripts-list-")
    assert result["message"].startswith("The answer is long: its start and end are here.")


def test_a_read_only_post_runs_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    result, events = run_tool(
        fake_openai,
        rpc,
        "RunGoogleMethod",
        {
            "method": "calendar.freebusy.query",
            "body": {
                "timeMin": "2026-10-09T00:00:00Z",
                "timeMax": "2026-10-10T00:00:00Z",
                "items": [{"id": USER}],
            },
        },
    )

    assert result["response"]["calendars"][USER] == {"busy": []}
    assert "approval.request" not in [e["type"] for e in events]


def test_requested_google_change_executes_the_exact_request(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.answer(
        "POST", "tasks.googleapis.com", "/tasks/v1/lists/@default/tasks", {"id": "task-1"}
    )
    result, events = run_tool(
        fake_openai,
        rpc,
        "RunGoogleMethod",
        {
            "method": "tasks.tasks.insert",
            "parameters": {"tasklist": "@default"},
            "body": {"title": "Call Priya"},
            "summary": "Add a task: Call Priya",
        },
    )
    assert result["message"].startswith("Done:")
    assert any(e["type"] == "approval.request" for e in events)
    [call] = fake_google.calls("tasks.googleapis.com")
    assert (call.method, call.body) == ("POST", {"title": "Call Priya"})


def test_a_google_change_is_named_on_what_atlas_did_by_its_own_summary(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.answer(
        "POST", "docs.googleapis.com", "/v1/documents", {"documentId": "doc-1", "title": "Plan"}
    )
    run_tool(
        fake_openai,
        rpc,
        "RunGoogleMethod",
        {
            "method": "docs.documents.create",
            "body": {"title": "Plan"},
            "summary": "Create the Google Doc titled Plan",
        },
    )
    texts = [r["text"] for r in rpc.call("trail.list", {"limit": 10})["records"]]
    assert "Create the Google Doc titled Plan" in texts
    assert "Ask Google" not in texts


def test_a_change_needs_a_summary_in_plain_words(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunGoogleMethod",
        {"method": "tasks.tasks.insert", "parameters": {"tasklist": "@default"}, "body": {}},
    )

    assert result == {
        "error": "summary is required for a change: say in plain words what it will do, for the"
        " user's card."
    }


def test_google_request_receipt_survives_a_followup(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.answer(
        "POST", "tasks.googleapis.com", "/tasks/v1/lists/@default/tasks", {"id": "task-1"}
    )
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunGoogleMethod",
        {
            "method": "tasks.tasks.insert",
            "parameters": {"tasklist": "@default"},
            "body": {"title": "Call Priya"},
            "summary": "Add a task: Call Priya",
        },
    )
    assert result["result_id"] == "task-1"
    [task] = [t for t in rpc.call("task.list")["tasks"] if t["instruction"] == "Do it in Google"]
    assert task["steps"][0]["status"] == "completed"


@pytest.mark.parametrize(
    ("method", "said"),
    [
        ("gmail.users.messages.delete", "Atlas never deletes"),
        ("gmail.users.messages.batchDelete", "Atlas never deletes"),
        ("gmail.users.settings.forwardingAddresses.create", "Atlas never changes"),
        ("calendar.acl.insert", "Atlas never changes"),
    ],
)
def test_what_atlas_never_does_is_refused_by_name(
    fake_openai: FakeOpenAI, rpc: Rpc, method: str, said: str
) -> None:
    result, events = run_tool(
        fake_openai, rpc, "RunGoogleMethod", {"method": method, "summary": "Do it"}
    )

    assert result["error"].startswith(said)
    assert "approval.request" not in [e["type"] for e in events]


@pytest.mark.parametrize(
    ("arguments", "said"),
    [
        ({"method": "nope.nothing"}, "No method 'nope.nothing'. Find it with SearchGoogleMethods."),
        (
            {"method": "meet.conferenceRecords.transcripts.list"},
            "meet.conferenceRecords.transcripts.list needs parent.",
        ),
        (
            {
                "method": "meet.conferenceRecords.transcripts.list",
                "parameters": {"parent": "x", "color": "red"},
            },
            "meet.conferenceRecords.transcripts.list has no parameter color.",
        ),
    ],
)
def test_a_call_that_doesnt_fit_its_method_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json, said: str
) -> None:
    result, _ = run_tool(fake_openai, rpc, "RunGoogleMethod", arguments)

    assert result == {"error": said}


def test_a_product_the_rep_didnt_allow_is_named(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, connected: str
) -> None:
    rpc.call("connection.remove", {"connection_id": connected})
    fake_google.accept_code("code-y", USER, scopes=[s for p, s in PRODUCTS if p == "Gmail"])
    sign_in(rpc, browser, "code-y")

    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunGoogleMethod",
        {"method": "calendar.calendarList.list"},
    )

    assert result["error"].startswith("rowan@example.com didn't allow Atlas to use Calendar.")


@pytest.mark.parametrize(
    "query",
    ["Meet transcripts", "add a task", "Forms responses", "find a contact in my address book"],
)
def test_a_new_connection_isnt_offered_contacts_tasks_meet_or_forms_methods(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    connected: str,
    query: str,
) -> None:
    connect_anew(rpc, browser, fake_google, connected)

    found = search(fake_openai, rpc, query)

    assert not [m for m in found if m.split(".")[0] in {"people", "tasks", "meet", "forms"}]


def test_a_new_connection_still_finds_drive_sheets_and_gmail_methods(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, connected: str
) -> None:
    connect_anew(rpc, browser, fake_google, connected)

    found = search(fake_openai, rpc, "share a file")

    assert "drive.permissions.create" in found[:3]


def test_a_new_connection_refuses_a_held_back_method_as_unknown_and_calls_nothing(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    connected: str,
) -> None:
    connect_anew(rpc, browser, fake_google, connected)

    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunGoogleMethod",
        {"method": "tasks.tasklists.list"},
    )

    assert result == {
        "error": "No method 'tasks.tasklists.list'. Find it with SearchGoogleMethods."
    }
    assert fake_google.calls("tasks.googleapis.com") == []


OLDER = "older@example.com"


@pytest.fixture
def new_first_then_older(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, connected: str
) -> None:
    """Two Google accounts: USER connected anew first, without Tasks, and OLDER second, connected
    before Connect Google held Tasks back."""
    connect_anew(rpc, browser, fake_google, connected)
    connect_google(rpc, browser, fake_google, OLDER, scopes=EARLIER_SCOPES)


@pytest.mark.usefixtures("new_first_then_older")
def test_search_still_lists_tasks_while_a_second_account_holds_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    assert "tasks.tasklists.list" in search(fake_openai, rpc, "list my task lists")


@pytest.mark.usefixtures("new_first_then_older")
def test_a_call_naming_no_account_runs_on_the_account_that_holds_its_product(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    lists = {"items": [{"id": "l1", "title": "Errands"}]}
    fake_google.answer("GET", "tasks.googleapis.com", "/tasks/v1/users/@me/lists", lists)

    result, _ = run_tool(fake_openai, rpc, "RunGoogleMethod", {"method": "tasks.tasklists.list"})

    assert result.get("response") == lists, result
    called = [fake_google.account_of(c.headers) for c in fake_google.calls("tasks.googleapis.com")]
    assert called == [OLDER]


@pytest.mark.usefixtures("new_first_then_older")
def test_a_call_naming_an_account_without_the_product_names_the_one_that_has_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    result, _ = run_tool(
        fake_openai, rpc, "RunGoogleMethod", {"method": "tasks.tasklists.list", "account": USER}
    )

    assert result == {"error": f"{USER} doesn't have Tasks in Atlas. Use {OLDER}."}
    assert fake_google.calls("tasks.googleapis.com") == []


def test_labelling_mail_and_marking_it_read_runs_at_once_with_no_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    path = "/gmail/v1/users/me/messages/m1/modify"
    fake_google.answer("POST", "gmail.googleapis.com", path, {"id": "m1", "labelIds": ["Label_7"]})
    tidy = {"addLabelIds": ["Label_7"], "removeLabelIds": ["UNREAD", "INBOX"]}

    result, events = run_tool(
        fake_openai,
        rpc,
        "RunGoogleMethod",
        {
            "method": "gmail.users.messages.modify",
            "parameters": {"userId": "me", "id": "m1"},
            "body": tidy,
        },
    )

    assert result["response"] == {"id": "m1", "labelIds": ["Label_7"]}
    assert "approval.request" not in [e["type"] for e in events]
    [call] = [c for c in fake_google.calls("gmail.googleapis.com") if c.url.path == path]
    assert call.body == tidy


@pytest.mark.parametrize(
    ("method", "body"),
    [
        ("gmail.users.messages.trash", None),
        ("gmail.users.messages.modify", {"addLabelIds": ["TRASH"]}),
        ("drive.files.update", {"trashed": True}),
    ],
)
def test_trashing_is_refused_like_deleting(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, method: str, body: Json | None
) -> None:
    arguments: Json = {"method": method, "parameters": {"userId": "me", "id": "m1"}}
    if method.startswith("drive."):
        arguments["parameters"] = {"fileId": "f1"}
    if body is not None:
        arguments["body"] = body

    result, events = run_tool(fake_openai, rpc, "RunGoogleMethod", {**arguments, "summary": "Bin"})

    assert result["error"].startswith("Atlas never deletes")
    assert "approval.request" not in [e["type"] for e in events]


# A reply to a comment on a document Atlas didn't make: with drive.file Google refuses it, so a
# card for it could only fail after the user approved it.
@pytest.mark.parametrize(
    ("method", "parameters"),
    [
        ("drive.replies.create", {"fileId": "proposal", "commentId": "dana-pricing"}),
        ("drive.replies.update", {"fileId": "proposal", "commentId": "c1", "replyId": "r1"}),
        ("drive.comments.create", {"fileId": "proposal"}),
        ("drive.comments.update", {"fileId": "proposal", "commentId": "c1"}),
    ],
)
def test_a_comment_on_a_file_atlas_didnt_make_is_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, method: str, parameters: Json
) -> None:
    result, events = run_tool(
        fake_openai,
        rpc,
        "RunGoogleMethod",
        {
            "method": method,
            "parameters": parameters,
            "body": {"content": "Approved: $18,000."},
            "summary": "Reply to Dana's comment",
        },
    )

    assert result["error"] == (
        "Atlas can't comment in this document: it comments only on the files it made."
        " Answer the person who commented by email or Slack, as a draft, or tell the user."
    )
    assert "approval.request" not in [e["type"] for e in events]
    assert not fake_google.calls("www.googleapis.com")


@pytest.mark.parametrize("method", ["drive.comments.delete", "drive.replies.delete"])
def test_deleting_a_comment_is_refused_like_deleting(
    fake_openai: FakeOpenAI, rpc: Rpc, method: str
) -> None:
    parameters = {"fileId": "proposal", "commentId": "c1", "replyId": "r1"}
    if method == "drive.comments.delete":
        del parameters["replyId"]

    result, events = run_tool(
        fake_openai, rpc, "RunGoogleMethod", {"method": method, "parameters": parameters}
    )

    assert result["error"].startswith("Atlas never deletes")
    assert "approval.request" not in [e["type"] for e in events]


def test_a_comment_on_a_file_atlas_made_goes_on_its_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.answer(
        "POST", "docs.googleapis.com", "/v1/documents", {"documentId": "doc-1", "title": "Plan"}
    )
    run_tool(
        fake_openai,
        rpc,
        "RunGoogleMethod",
        {"method": "docs.documents.create", "body": {"title": "Plan"}, "summary": "Make Plan"},
    )
    path = "/drive/v3/files/doc-1/comments"
    fake_google.answer("POST", "www.googleapis.com", path, {"id": "c9"})

    result, events = run_tool(
        fake_openai,
        rpc,
        "RunGoogleMethod",
        {
            "method": "drive.comments.create",
            "parameters": {"fileId": "doc-1"},
            "body": {"content": "Numbers checked."},
            "summary": "Comment on Plan",
        },
    )

    assert "error" not in result
    assert any(e["type"] == "approval.request" for e in events)
    [call] = [c for c in fake_google.calls("www.googleapis.com") if c.url.path == path]
    assert call.body == {"content": "Numbers checked."}


@pytest.mark.usefixtures("pages_look_fine")
def test_a_comment_on_a_document_atlas_published_to_drive_goes_on_its_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    published, _ = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "Acme proposal.docx",
            "save_to_drive": True,
            "google_format": True,
            "title": "Acme proposal",
            "blocks": [{"text": "Annual price: 42000"}],
        },
    )
    file_id = published["drive_file"]["file_id"]
    path = f"/drive/v3/files/{file_id}/comments"
    fake_google.answer("POST", "www.googleapis.com", path, {"id": "c9"})

    result, events = run_tool(
        fake_openai,
        rpc,
        "RunGoogleMethod",
        {
            "method": "drive.comments.create",
            "parameters": {"fileId": file_id},
            "body": {"content": "Numbers checked."},
            "summary": "Comment on Acme proposal",
        },
    )

    assert "error" not in result, result
    assert any(e["type"] == "approval.request" for e in events)
    [call] = [c for c in fake_google.calls("www.googleapis.com") if c.url.path == path]
    assert call.body == {"content": "Numbers checked."}
