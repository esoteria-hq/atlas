"""Existing accounts receive one bounded assessment and deepen real historical evidence."""

import time
from datetime import timedelta

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.google_accounts import connect_google
from tests.api.model_calls import wait_calls
from tests.api.open_item_writes import file_call
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail


def test_rollout_reviews_existing_mail_and_deepens_an_actual_old_obligation_once(
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
) -> None:
    def application(enabled: bool):
        return create_app(
            openai=fake_openai.client(),
            providers=Providers(fake_google.provider()),
            clock=clock,
            observe_sources=enabled,
            learn_your_voice=False,
        )

    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "old-invoice",
            sender="Supplier <billing@acme.com>",
            subject="Unpaid invoice",
            text="Invoice OLD-7 remains unpaid. Please arrange payment.",
            received=int((clock() - timedelta(days=120)).timestamp() * 1000),
        )
    )
    with rep_client(application(False)) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = connect_google(rpc, browser, fake_google, "rep@acme.com")
        assert fake_openai.requests == []
    fake_openai.reply(ToolCall("SearchEmailThreads", {"words": "unpaid invoice"}))
    fake_openai.reply(
        ToolCall("ReadEmailThread", {"account": "rep@acme.com", "thread_id": "old-invoice"})
    )
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "old-invoice-7",
                    "text": "Resolve invoice OLD-7.",
                    "done_when": "Invoice OLD-7 payment is verified.",
                    "next": "Check current supplier/payment evidence.",
                    "waiting_on": "user",
                    "check_at": clock().timestamp() + 86400,
                    "source_refs": [
                        {
                            "source": "mail.thread",
                            "connection_id": account,
                            "resource": "old-invoice",
                        }
                    ],
                    "evidence": (
                        "Actual available 120-day-old supplier email still requests payment; "
                        "completion is not known."
                    ),
                }
            ),
        )
    )
    fake_openai.reply(
        "The real pending invoice is tracked privately, with incomplete payment coverage."
    )
    with rep_client(application(True)) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        wait_calls(rpc, fake_openai, 4)
        assert "OLD-7 remains unpaid" not in str(fake_openai.requests[0]["input"])
        assert "OLD-7 remains unpaid" in str(fake_openai.requests[-1]["input"])
        assert "complete_history" in str(fake_openai.requests[0]["input"])
        assert rpc.call("execution.list")["cards"] == []
    before = len(fake_openai.requests)
    with rep_client(application(True)) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        time.sleep(0.7)
        assert len(fake_openai.requests) == before
        from tests.api.test_open_item_identity import perform

        session = rpc.call("session.create")["session_id"]
        pending = perform(fake_openai, rpc, session, {"action": "search"})
        assert pending["total"] == 1
        assert pending["items"][0]["source_refs"][0]["resource"] == "old-invoice"
        assert pending["items"][0]["status"] == "open"
