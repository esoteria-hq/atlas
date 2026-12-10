"""Chat reads Gmail: SearchEmailThreads across every connected Gmail, ReadEmailThread as plain
text."""

import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from atlas import config
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.tool_results import result_item
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.google_data import Mail

type Json = dict[str, Any]


def run_tool(fake_openai: FakeOpenAI, rpc: Rpc, name: str, arguments: Json) -> Json:
    fake_openai.reply(ToolCall(name, arguments, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Look in my email")
    output = result_item(fake_openai, "call-1")
    return json.loads(output["output"])


def test_chat_offers_the_email_tools(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply("Hi.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Hi")

    names = [tool["name"] for tool in fake_openai.requests[0]["tools"]]
    assert {"SearchEmailThreads", "ReadEmailThread"} <= set(names)


def test_email_search_looks_in_every_connected_gmail_and_labels_each_thread(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    connect_google(rpc, browser, fake_google, "rowan.k@example.com")
    fake_google.mailbox("rowan@example.com").add(
        Mail(
            "t1",
            "Priya Rao <priya@acme.com>",
            "Contract",
            text="Signed copy attached.",
            unread=True,
        ),
        Mail("t1", "Rowan <rowan@example.com>", "Re: Contract", text="Thanks Priya!"),
    )
    fake_google.mailbox("rowan.k@example.com").add(
        Mail("t9", "Priya <priya.rao.example@gmail.com>", "Dinner", text="Contract aside, dinner?")
    )

    result = run_tool(
        fake_openai, rpc, "SearchEmailThreads", {"from": "priya@acme.com", "words": "contract"}
    )

    assert fake_google.searches("rowan@example.com") == ["from:priya@acme.com contract"]
    assert fake_google.searches("rowan.k@example.com") == ["from:priya@acme.com contract"]
    assert result["threads"] == [
        {
            "account": "rowan@example.com",
            "thread_id": "t1",
            "subject": "Contract",
            "from": "Rowan <rowan@example.com>",
            "date": "2026-10-09T16:30:00+00:00",
            "messages": 2,
            "unread": True,
            "snippet": "Thanks Priya!",
        },
        {
            "account": "rowan.k@example.com",
            "thread_id": "t9",
            "subject": "Dinner",
            "from": "Priya <priya.rao.example@gmail.com>",
            "date": "2026-10-09T16:30:00+00:00",
            "messages": 1,
            "unread": False,
            "snippet": "Contract aside, dinner?",
        },
    ]
    assert result["message"] == "Found 2 threads."


def test_email_search_turns_each_field_into_gmails_search_words(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")

    run_tool(
        fake_openai,
        rpc,
        "SearchEmailThreads",
        {
            "from": "Priya Rao",
            "to": "rowan@example.com",
            "subject": "Q4 pricing",
            "words": "contract renewal",
            "after": "2026-10-01",
            "before": "2026-10-09",
            "unread": True,
            "has_attachment": True,
            "query": "label:clients",
        },
    )

    assert fake_google.searches("rowan@example.com") == [
        'from:"Priya Rao" to:rowan@example.com subject:"Q4 pricing" contract renewal'
        " after:1790812800 before:1791504000 is:unread has:attachment label:clients"
    ]


def test_email_search_days_begin_at_midnight_where_the_rep_is(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    kolkata = ZoneInfo("Asia/Kolkata")

    def at(day: int, hour: int) -> int:
        return int(datetime(2026, 10, day, hour, tzinfo=kolkata).timestamp() * 1000)

    # Early on 1 October in Kolkata is still 30 September in California, where Gmail reads a bare
    # date.
    fake_google.mailbox("rowan@example.com").add(
        Mail("t1", "Priya <priya@acme.com>", "Early", received=at(1, 5)),
        Mail("t2", "Priya <priya@acme.com>", "Next morning", received=at(2, 6)),
    )

    result = run_tool(
        fake_openai, rpc, "SearchEmailThreads", {"after": "2026-10-01", "before": "2026-10-02"}
    )

    assert [thread["subject"] for thread in result["threads"]] == ["Early"]


def test_a_thread_found_is_shown_by_its_newest_email_received_not_the_reps_draft(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    fake_google.mailbox("rowan@example.com").add(
        Mail("t1", "Priya Rao <priya@acme.com>", "Contract", text="Signed copy attached."),
        Mail("t1", "Rowan <rowan@example.com>", "Re: Contract", text="Half-wri", labels=("DRAFT",)),
    )

    result = run_tool(fake_openai, rpc, "SearchEmailThreads", {"words": "contract"})

    [thread] = result["threads"]
    assert (thread["from"], thread["snippet"], thread["messages"]) == (
        "Priya Rao <priya@acme.com>",
        "Signed copy attached.",
        1,
    )


def test_email_read_thread_gives_every_message_as_plain_text(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    fake_google.mailbox("rowan@example.com").add(
        Mail(
            "t1",
            "Priya Rao <priya@acme.com>",
            "Contract",
            html="<html><style>p{color:red}</style><p>Hi Rowan,</p><p>Signed &amp; attached."
            "<br>Priya</p><script>track()</script></html>",
            cc="Raj <raj@acme.com>",
            attachments=[("contract.pdf", 52_000)],
        ),
        Mail("t1", "Rowan <rowan@example.com>", "Re: Contract", text="Thanks Priya!"),
    )

    result = run_tool(
        fake_openai, rpc, "ReadEmailThread", {"account": "rowan@example.com", "thread_id": "t1"}
    )

    assert result["subject"] == "Contract"
    first, second = result["messages"]
    assert first["from"] == "Priya Rao <priya@acme.com>"
    assert first["cc"] == "Raj <raj@acme.com>"
    assert first["text"] == "Hi Rowan,\n\nSigned & attached.\nPriya"
    assert first["attachments"] == [
        {"name": "contract.pdf", "size": 52_000, "attachment_id": "att-contract.pdf"}
    ]
    assert first["message_id"] == "t1-1"
    assert second["text"] == "Thanks Priya!"
    assert result["message"] == "Read 2 messages."


def test_the_users_unsent_draft_in_a_thread_is_read_as_a_draft_never_as_sent_mail(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    fake_google.mailbox("rowan@example.com").add(
        Mail("t1", "Olivia <olivia@acme.com>", "Pricing", text="Can you do 10% off?"),
        Mail("t1", "Rowan <rowan@example.com>", "Re: Pricing", text="8% works.", labels=("DRAFT",)),
    )

    result = run_tool(
        fake_openai, rpc, "ReadEmailThread", {"account": "rowan@example.com", "thread_id": "t1"}
    )

    asked, drafted = result["messages"]
    assert "draft" not in asked
    assert drafted["draft"] == "Unsent draft, saved in the user's mailbox: nobody has received it."
    assert list(drafted)[:2] == ["message_id", "draft"]
    assert drafted["text"] == "8% works."
    assert result["message"] == "Read 2 messages, 1 of them an unsent draft."


def test_a_thread_too_long_to_send_whole_is_cut_and_says_how_to_narrow_it(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    long_text = "Clause. " * 5_000
    fake_google.mailbox("rowan@example.com").add(
        *[Mail("t1", "Priya <priya@acme.com>", "Contract", text=long_text) for _ in range(8)]
    )

    result = run_tool(
        fake_openai, rpc, "ReadEmailThread", {"account": "rowan@example.com", "thread_id": "t1"}
    )

    assert len(json.dumps(result)) < 45_000
    assert len(result["messages"]) == 8
    assert "[Cut:" in result["messages"][-1]["text"]
    assert "latest" in result["message"]
    assert result["saved_as"].startswith("saved/email-contract-t1-")
    assert result["note"].startswith("Some of this was cut to fit. The whole of it is saved as")


def test_email_read_thread_can_read_only_the_latest_messages(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    fake_google.mailbox("rowan@example.com").add(
        *[Mail("t1", "Priya <priya@acme.com>", "Contract", text=f"Note {i}") for i in range(5)]
    )

    result = run_tool(
        fake_openai,
        rpc,
        "ReadEmailThread",
        {"account": "rowan@example.com", "thread_id": "t1", "latest": 2},
    )

    assert [message["text"] for message in result["messages"]] == ["Note 3", "Note 4"]
    assert result["message"] == "Read the latest 2 of 5 messages."


def test_with_no_account_connected_the_email_tools_say_to_connect_one(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    result = run_tool(fake_openai, rpc, "SearchEmailThreads", {"words": "contract"})

    assert result == {
        "error": "No email account is connected. Ask the user to connect Google or Microsoft on"
        " the Connectors page."
    }


def test_reading_a_thread_in_an_account_that_isnt_connected_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")

    result = run_tool(
        fake_openai, rpc, "ReadEmailThread", {"account": "someone@else.com", "thread_id": "t1"}
    )

    assert result == {
        "error": "someone@else.com isn't connected. Connected: rowan@example.com (Google)."
    }


def test_email_read_thread_accepts_the_connections_id_from_an_open_item_source(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    fake_google.mailbox("rowan@example.com").add(
        Mail("t1", "Priya <priya@acme.com>", "Contract", text="Signed today.")
    )
    [connection] = rpc.call("connection.list")["connections"]

    result = run_tool(
        fake_openai,
        rpc,
        "ReadEmailThread",
        {"account": connection["id"], "thread_id": "t1"},
    )

    assert [message["text"] for message in result["messages"]] == ["Signed today."]


def test_each_message_tells_the_model_which_accounts_are_connected(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    connect_google(rpc, browser, fake_google, "rowan.k@example.com")
    fake_openai.reply("Hi.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Hi")

    text = conversation(fake_openai.requests[0])[-1]["content"]
    assert text.endswith(
        "\n[Connected when sent: rowan@example.com (Google), rowan.k@example.com (Google)]"
    )


def test_a_mailbox_that_cant_be_searched_is_named_and_the_others_still_answer(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    connect_google(rpc, browser, fake_google, "rowan.k@example.com")
    fake_google.mailbox("rowan.k@example.com").add(Mail("t9", "Priya <p@acme.com>", "Dinner"))
    fake_google.refuse_gmail("rowan@example.com", 500)

    result = run_tool(fake_openai, rpc, "SearchEmailThreads", {"words": "dinner"})

    assert [thread["thread_id"] for thread in result["threads"]] == ["t9"]
    assert result["problems"] == ["rowan@example.com: Google answered with an error (500)."]


def a_kolkata_user_with_an_email_dated_in_utc(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    fake_google.mailbox("rowan@example.com").add(
        Mail(
            "t1",
            "buyer@acme.com",
            "ACME-17 accepted",
            text="Approved. Proceed.",
            date="Tue, 03 Nov 2026 07:41:46 +0000",
        )
    )


def test_an_emails_time_is_read_on_the_users_clock(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    a_kolkata_user_with_an_email_dated_in_utc(rpc, browser, fake_google)

    result = run_tool(
        fake_openai, rpc, "ReadEmailThread", {"account": "rowan@example.com", "thread_id": "t1"}
    )

    assert result["messages"][0]["date"] == "2026-11-03T13:11:46+05:30"
    assert result["times_in"] == "Asia/Kolkata"


def test_a_found_threads_time_is_on_the_users_clock(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    a_kolkata_user_with_an_email_dated_in_utc(rpc, browser, fake_google)

    result = run_tool(fake_openai, rpc, "SearchEmailThreads", {"words": "ACME-17"})

    assert result["threads"][0]["date"] == "2026-11-03T13:11:46+05:30"
    assert result["times_in"] == "Asia/Kolkata"
