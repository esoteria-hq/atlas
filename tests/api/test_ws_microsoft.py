"""Connecting Microsoft and using Outlook mail: the same tools and cards as Gmail, an IT admin's
approval when a company needs it, and Microsoft's rotating refresh tokens."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from fastapi.testclient import TestClient

from atlas import config
from atlas.integrations.tokens import read_private
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.api.tool_results import result_item
from tests.fakes.documents import pdf_with
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import CLIENT_ID, FakeMicrosoft, OutlookMail
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail

type Json = dict[str, Any]

OUTLOOK = "rowan@contoso.com"
EVERY_MICROSOFT_PRODUCT = [
    "Outlook",
    "Calendar",
    "OneDrive",
    "Contacts",
    "To Do",
    "OneNote",
    "Teams",
]


def run_tool(
    fake_openai: FakeOpenAI, rpc: Rpc, name: str, arguments: Json
) -> tuple[Json, list[Json]]:
    fake_openai.reply(ToolCall(name, arguments, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Look in my Outlook")
    item = result_item(fake_openai, "call-1")
    result = json.loads(item["output"])
    if "approval_id" in result:
        from tests.api.action_decisions import commit
        from tests.api.action_decisions import result as reviewed_result

        result = reviewed_result(commit(fake_openai, rpc, events))
    return result, events


def consent(rpc: Rpc) -> tuple[str, dict[str, str]]:
    url: str = rpc.call("connection.start", {"provider": "microsoft"})["url"]
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path}", dict(parse_qsl(parts.query))


def approve_until_settled(rpc: Rpc, card: Json) -> Json:
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    while True:
        event = rpc.event()
        status = event["payload"].get("card", {}).get("status")
        if event["type"] == "approval.update" and status not in ("pending", "sending"):
            return event["payload"]["card"]


def test_connect_microsoft_opens_microsofts_consent_page_for_work_and_personal_accounts(
    rpc: Rpc,
) -> None:
    page, query = consent(rpc)

    assert page == "https://login.microsoftonline.com/common/oauth2/v2.0/authorize"
    assert query["client_id"] == CLIENT_ID
    scopes = set(query["scope"].split())
    assert {"offline_access", "Mail.ReadWrite", "Mail.Send", "Calendars.ReadWrite"} <= scopes
    assert {"Files.ReadWrite.All", "Chat.ReadWrite", "OnlineMeetingTranscript.Read.All"} <= scopes
    assert (query["prompt"], query["response_mode"]) == ("select_account", "query")
    assert query["code_challenge_method"] == "S256"


def test_coming_back_from_microsoft_connects_the_account(
    rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.accept_code("code-1", "Rowan@Contoso.com", name="Rowan K")
    _, query = consent(rpc)

    page = browser.get("/oauth/callback", params={"code": "code-1", "state": query["state"]})

    assert "rowan@contoso.com is connected" in page.text
    [connection] = rpc.call("connection.list")["connections"]
    assert (connection["provider"], connection["address"], connection["name"]) == (
        "microsoft",
        OUTLOOK,
        "Rowan K",
    )
    assert connection["products"] == EVERY_MICROSOFT_PRODUCT


def test_a_company_that_must_approve_atlas_gets_its_admin_a_link(
    rpc: Rpc, browser: TestClient
) -> None:
    _, query = consent(rpc)

    page = browser.get(
        "/oauth/callback",
        params={
            "error": "access_denied",
            "error_description": "AADSTS90094: An administrator of Contoso has set a policy...",
            "state": query["state"],
        },
    )
    listed = rpc.call("connection.list")

    assert "your company's IT admin needs to approve Atlas first" in page.text
    problem = listed["sign_in_problem"]
    admin_link: str = problem["admin_link"]
    assert problem["provider"] == "microsoft"
    assert problem["text"].startswith("Not connected: your company's IT admin")
    link = urlsplit(admin_link)
    assert (link.netloc, link.path) == (
        "login.microsoftonline.com",
        "/organizations/v2.0/adminconsent",
    )
    assert dict(parse_qsl(link.query))["client_id"] == CLIENT_ID
    assert admin_link.replace("&", "&amp;") in page.text
    assert listed["connections"] == []

    consent(rpc)

    assert rpc.call("connection.list")["sign_in_problem"] is None


def test_the_admins_approval_comes_back_to_a_thank_you(browser: TestClient) -> None:
    page = browser.get(
        "/oauth/callback",
        params={"admin_consent": "True", "tenant": "contoso", "state": f"v1.rowan.{'0' * 64}"},
    )

    assert page.status_code == 200
    assert "Atlas is approved for your company" in page.text


def test_the_admins_refusal_says_atlas_isnt_approved(browser: TestClient) -> None:
    page = browser.get(
        "/oauth/callback",
        params={
            "admin_consent": "True",
            "error": "access_denied",
            "error_description": "AADSTS65004: The resource owner or authorization server denied"
            " the request.",
            "state": f"v1.rowan.{'0' * 64}",
        },
    )

    assert "<h1>Not approved</h1>" in page.text
    assert "Atlas is approved" not in page.text


def test_coming_back_from_asking_the_admin_says_to_connect_once_they_approve(
    rpc: Rpc, browser: TestClient
) -> None:
    _, query = consent(rpc)

    page = browser.get(
        "/oauth/callback",
        params={
            "error": "access_denied",
            "error_description": "AADSTS65004: User declined to consent to access the app.",
            "state": query["state"],
        },
    )

    said = (
        "Not connected: you said no on Microsoft's page or asked your IT admin to approve Atlas."
        " If you asked, press Connect again once they have."
    )
    assert said in page.text
    assert rpc.call("connection.list")["sign_in_problem"]["text"] == said


def test_microsofts_rotated_refresh_token_replaces_the_old_one(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    isolated_home: Any,
) -> None:
    connection_id = connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    fake_microsoft.expire_access(OUTLOOK)

    run_tool(fake_openai, rpc, "SearchEmailThreads", {"words": "contract"})
    fake_microsoft.expire_access(OUTLOOK)
    run_tool(fake_openai, rpc, "SearchEmailThreads", {"words": "renewal"})

    stored = read_private(isolated_home / "credentials" / f"{connection_id}.json")
    assert [r.form["refresh_token"] for r in fake_microsoft.refreshes] == [
        "ms-refresh-1",
        "ms-refresh-2",
    ]
    assert stored["refresh_token"] == "ms-refresh-3"
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["state"] == "connected"


def test_removing_a_microsoft_connection_forgets_it_here(
    rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connection_id = connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    asked = len(fake_microsoft.requests)

    rpc.call("connection.remove", {"connection_id": connection_id})

    assert rpc.call("connection.list")["connections"] == []
    assert len(fake_microsoft.requests) == asked


def test_email_search_spans_gmail_and_outlook_together(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    fake_google.mailbox("rowan@example.com").add(
        Mail("t1", "Priya <priya@acme.com>", "Contract", text="Signed.", received=1_760_000_000_000)
    )
    fake_microsoft.mailbox(OUTLOOK).add(
        OutlookMail(
            "m1",
            "conv-1",
            "Raj <raj@acme.com>",
            "Renewal",
            text="Renewing.",
            received="2026-10-09T13:30:00Z",
        ),
        OutlookMail(
            "m2",
            "conv-1",
            "Raj <raj@acme.com>",
            "RE: Renewal",
            text="Signed too.",
            received="2026-10-09T14:30:00Z",
            unread=True,
        ),
    )

    result, _ = run_tool(
        fake_openai, rpc, "SearchEmailThreads", {"from": "acme.com", "words": "signed"}
    )

    assert fake_microsoft.searches(OUTLOOK) == ['"from:\\"acme.com\\" signed"']
    assert [(t["account"], t["thread_id"]) for t in result["threads"]] == [
        (OUTLOOK, "conv-1"),
        ("rowan@example.com", "t1"),
    ]
    outlook = result["threads"][0]
    assert (outlook["from"], outlook["messages"], outlook["unread"], outlook["snippet"]) == (
        "Raj <raj@acme.com>",
        2,
        True,
        "Signed too.",
    )
    assert outlook["subject"] == "Renewal"


def test_threads_from_gmail_and_outlook_are_listed_newest_first_together(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    afternoon = datetime(2026, 10, 9, 14, tzinfo=UTC)
    fake_google.mailbox("rowan@example.com").add(
        Mail("t-two", "Priya <priya@acme.com>", "Pricing", text="Signed.", received=_ms(afternoon)),
        Mail(
            "t-half-past",
            "Priya <priya@acme.com>",
            "Terms",
            text="Signed here too.",
            received=_ms(afternoon + timedelta(minutes=30, milliseconds=500)),
        ),
    )
    fake_microsoft.mailbox(OUTLOOK).add(
        OutlookMail(
            "m1", "conv-early", "Raj <raj@acme.com>", "Renewal", text="Signed.",
            received="2026-10-09T13:30:00Z",
        ),
        OutlookMail(
            "m2", "conv-late", "Raj <raj@acme.com>", "Order", text="Signed.",
            received="2026-10-09T14:30:00Z",
        ),
    )  # fmt: skip

    result, _ = run_tool(fake_openai, rpc, "SearchEmailThreads", {"words": "signed"})

    assert [t["thread_id"] for t in result["threads"]] == [
        "t-half-past",
        "conv-late",
        "t-two",
        "conv-early",
    ]


def _ms(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


def test_outlook_search_by_sender_recipient_and_subject_is_one_clause_graph_can_read(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    fake_microsoft.mailbox(OUTLOOK).add(
        OutlookMail("m1", "conv-1", "Raj <raj@acme.com>", 'Pricing "final"', text="Attached.")
    )

    result, _ = run_tool(
        fake_openai,
        rpc,
        "SearchEmailThreads",
        {"from": "raj@acme.com", "to": OUTLOOK, "subject": 'Pricing "final"'},
    )

    assert [t["thread_id"] for t in result["threads"]] == ["conv-1"]
    assert fake_microsoft.searches(OUTLOOK) == [
        f'"from:\\"raj@acme.com\\" to:\\"{OUTLOOK}\\" subject:\\"Pricing final\\""'
    ]


def test_outlook_days_begin_at_midnight_where_the_rep_is(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    fake_microsoft.mailbox(OUTLOOK).add(
        OutlookMail(
            "m1", "conv-evening", "raj@acme.com", "Evening", received="2026-09-30T14:30:00Z"
        ),
        OutlookMail("m2", "conv-early", "raj@acme.com", "Early", received="2026-09-30T23:30:00Z"),
        OutlookMail("m3", "conv-next", "raj@acme.com", "Next day", received="2026-10-02T00:30:00Z"),
    )

    result, _ = run_tool(
        fake_openai, rpc, "SearchEmailThreads", {"after": "2026-10-01", "before": "2026-10-02"}
    )

    assert [t["thread_id"] for t in result["threads"]] == ["conv-early"]


def test_outlook_words_search_whole_days_either_side_then_keeps_the_reps_days(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    fake_microsoft.mailbox(OUTLOOK).add(
        OutlookMail(
            "m1", "conv-evening", "raj@acme.com", "Renewal", received="2026-09-30T14:30:00Z"
        ),
        OutlookMail("m2", "conv-early", "raj@acme.com", "Renewal", received="2026-09-30T23:30:00Z"),
        OutlookMail("m3", "conv-next", "raj@acme.com", "Renewal", received="2026-10-02T00:30:00Z"),
    )

    result, _ = run_tool(
        fake_openai,
        rpc,
        "SearchEmailThreads",
        {"words": "renewal", "after": "2026-10-01", "before": "2026-10-02"},
    )

    assert fake_microsoft.searches(OUTLOOK) == [
        '"renewal received>=2026-09-30 received<2026-10-03"'
    ]
    assert [t["thread_id"] for t in result["threads"]] == ["conv-early"]


def test_unread_outlook_mail_is_found_however_much_read_mail_came_after_it(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    fake_microsoft.mailbox(OUTLOOK).add(
        OutlookMail("old", "conv-old", "Raj <raj@acme.com>", "Renewal", unread=True),
        *(
            OutlookMail(
                f"m{n}", f"conv-{n}", "news@acme.com", "News", received=f"2026-10-10T12:{n:02}:00Z"
            )
            for n in range(60)
        ),
    )

    result, _ = run_tool(fake_openai, rpc, "SearchEmailThreads", {"unread": True})

    assert [(t["thread_id"], t["unread"]) for t in result["threads"]] == [("conv-old", True)]


def test_an_outlook_conversation_reads_as_plain_text_with_its_attachments(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    contract = pdf_with("Signed by Raj")
    fake_microsoft.mailbox(OUTLOOK).add(
        OutlookMail(
            "m1",
            "conv-1",
            "Raj <raj@acme.com>",
            "Renewal",
            text="Attached.",
            files={"renewal.pdf": contract},
        ),
        OutlookMail(
            "m2",
            "conv-1",
            "Rowan <rowan@contoso.com>",
            "RE: Renewal",
            text="Thanks!",
            received="2026-10-09T15:00:00Z",
        ),
    )

    thread, _ = run_tool(
        fake_openai, rpc, "ReadEmailThread", {"account": OUTLOOK, "thread_id": "conv-1"}
    )
    first = thread["messages"][0]
    attachment = first["attachments"][0]
    read, _ = run_tool(
        fake_openai,
        rpc,
        "ReadConnectedFile",
        {
            "account": OUTLOOK,
            "message_id": first["message_id"],
            "attachment_id": attachment["attachment_id"],
        },
    )

    assert [m["text"] for m in thread["messages"]] == ["Attached.", "Thanks!"]
    assert first["from"] == "Raj <raj@acme.com>"
    assert attachment["name"] == "renewal.pdf"
    assert "Signed by Raj" in read["text"]


def test_the_users_unsent_outlook_draft_reads_as_a_draft_and_a_found_thread_shows_mail_received(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    fake_microsoft.mailbox(OUTLOOK).add(
        OutlookMail("m1", "conv-1", "Olivia <olivia@acme.com>", "Pricing", text="10% off?"),
        OutlookMail(
            "m2",
            "conv-1",
            "Rowan <rowan@contoso.com>",
            "RE: Pricing",
            text="8% works.",
            to=["olivia@acme.com"],
            received="2026-10-09T15:00:00Z",
            folder="drafts",
        ),
    )

    thread, _ = run_tool(
        fake_openai, rpc, "ReadEmailThread", {"account": OUTLOOK, "thread_id": "conv-1"}
    )
    found, _ = run_tool(fake_openai, rpc, "SearchEmailThreads", {"words": "pricing"})

    asked, drafted = thread["messages"]
    assert "draft" not in asked
    assert drafted["draft"] == "Unsent draft, saved in the user's mailbox: nobody has received it."
    [listed] = found["threads"]
    assert (listed["from"], listed["snippet"], listed["messages"]) == (
        "Olivia <olivia@acme.com>",
        "10% off?",
        1,
    )


def test_a_reply_from_outlook_waits_for_the_rep_then_goes_in_its_conversation(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK, name="Rowan K")
    fake_microsoft.mailbox(OUTLOOK).add(
        OutlookMail("m1", "conv-1", "Raj <raj@acme.com>", "Renewal", text="Ready?")
    )

    _, _events = run_tool(
        fake_openai,
        rpc,
        "email_send",
        {"account": OUTLOOK, "thread_id": "conv-1", "body": "Yes, ready."},
    )

    [sent] = fake_microsoft.mailbox(OUTLOOK).sent
    assert sent.reply_to == "m1"
    assert sent.body["body"]["contentType"] == "HTML"
    assert "<p>Yes, ready.</p>" in sent.body["body"]["content"]
    assert sent.body["toRecipients"] == [
        {"emailAddress": {"address": "raj@acme.com", "name": "Raj"}}
    ]


def test_an_outlook_reply_answers_the_newest_mail_received_not_the_users_unsent_draft(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK, name="Rowan K")
    fake_microsoft.mailbox(OUTLOOK).add(
        OutlookMail("m1", "conv-1", "Raj <raj@acme.com>", "Renewal", text="Ready?"),
        OutlookMail(
            "m2",
            "conv-1",
            "Rowan <rowan@contoso.com>",
            "RE: Renewal",
            text="Almost",
            to=["raj@acme.com"],
            received="2026-10-09T15:00:00Z",
            folder="drafts",
        ),
    )

    _, _events = run_tool(
        fake_openai,
        rpc,
        "email_send",
        {"account": OUTLOOK, "thread_id": "conv-1", "body": "Yes, ready."},
    )

    [sent] = fake_microsoft.mailbox(OUTLOOK).sent
    assert sent.reply_to == "m1"


def test_a_new_email_and_a_draft_from_outlook(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    new = {"account": OUTLOOK, "to": ["priya@acme.com"], "subject": "Hello", "body": "Hi Priya."}

    _, _events = run_tool(fake_openai, rpc, "email_send", new)
    drafted, _ = run_tool(fake_openai, rpc, "SaveEmailDraft", {**new, "subject": "Later"})

    box = fake_microsoft.mailbox(OUTLOOK)
    assert [(d.body["subject"], d.reply_to) for d in box.sent] == [("Hello", None)]
    assert [d.body["subject"] for d in box.saved] == ["Later"]
    assert drafted["message"] == f"Saved to the drafts of {OUTLOOK}. Nothing was sent."


def test_a_reply_drafted_again_in_outlook_takes_the_earlier_drafts_place(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    fake_microsoft.mailbox(OUTLOOK).add(
        OutlookMail("m1", "conv-1", "Raj <raj@acme.com>", "Renewal", text="Ready?")
    )
    reply = {"account": OUTLOOK, "thread_id": "conv-1"}

    run_tool(fake_openai, rpc, "SaveEmailDraft", {**reply, "body": "Tuesday?"})
    run_tool(fake_openai, rpc, "SaveEmailDraft", {**reply, "body": "Wednesday?"})

    [kept] = fake_microsoft.mailbox(OUTLOOK).saved
    assert "Wednesday?" in kept.body["body"]["content"]


def test_a_reply_draft_the_user_reworded_in_outlook_is_left_as_they_have_it(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    fake_microsoft.mailbox(OUTLOOK).add(
        OutlookMail("m1", "conv-1", "Raj <raj@acme.com>", "Renewal", text="Ready?")
    )
    reply = {"account": OUTLOOK, "thread_id": "conv-1"}
    run_tool(fake_openai, rpc, "SaveEmailDraft", {**reply, "body": "Tuesday?"})
    [first] = fake_microsoft.mailbox(OUTLOOK).saved
    fake_microsoft.reword_draft(OUTLOOK, first.draft_id, "Tuesday at 11, Raj?")

    drafted, _ = run_tool(fake_openai, rpc, "SaveEmailDraft", {**reply, "body": "Wednesday?"})

    [kept] = fake_microsoft.mailbox(OUTLOOK).saved
    assert kept.body["body"]["content"] == "Tuesday at 11, Raj?"
    assert "changed" in drafted["error"]
