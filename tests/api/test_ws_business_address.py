"""The rep's business address: the company name and postal address every email of a campaign Atlas
runs ends with, read and saved over the wire, and asked for once in chat, on
the first quote that sends, then kept."""

import pytest
from fastapi.testclient import TestClient

from atlas.integrations.blitz import KEY_NAME
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc, RpcError
from tests.api.sales_quotes import ADDRESS, FOOTER, Json, output_of, price_list, propose
from tests.api.slack_cards import card_of
from tests.fakes.fake_blitz import KEY
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

QUOTE: Json = {
    "who": "The 3 heads of sales you listed",
    "lines": [{"step": "work_emails", "most": 3}, {"step": "research_and_writing", "most": 3}],
    "sending": {"mailbox": "rep@acme.com", "emails": 2, "over_days": 4},
}


def test_the_business_address_is_unset_until_the_rep_saves_it(rpc: Rpc) -> None:
    assert rpc.call("rep.business_address") == {"business_address": None}

    saved = rpc.call(
        "rep.save_business_address",
        {"company": "  Acme   Inc ", "address": "1 Main St\n Springfield, IL 62701  "},
    )

    expected = {"company": "Acme Inc", "address": "1 Main St, Springfield, IL 62701"}
    assert saved == expected
    assert rpc.call("rep.business_address") == {"business_address": expected}


def test_any_character_typed_in_the_address_is_kept_and_atlas_reads_on(rpc: Rpc) -> None:
    # As with the user's name (test_ws_rep.py): a character YAML can't print, typed here, once
    # left config.yaml unreadable.
    expected = {"company": "Acme ￿ Inc", "address": "1 Main St 😀, “Springfield”"}

    assert rpc.call("rep.save_business_address", expected) == expected
    assert rpc.call("rep.business_address") == {"business_address": expected}
    assert rpc.call("rep.get")["timezone"] is None


@pytest.mark.parametrize(
    ("company", "address"), [("", "1 Main St"), ("Acme Inc", "  "), ("Acme", "x" * 301)]
)
def test_a_business_address_needs_a_company_and_an_address(
    rpc: Rpc, company: str, address: str
) -> None:
    with pytest.raises(RpcError):
        rpc.call("rep.save_business_address", {"company": company, "address": address})

    assert rpc.call("rep.business_address") == {"business_address": None}


def test_atlas_asks_for_the_business_address_once_and_keeps_the_reps_answer(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    monkeypatch.setenv(KEY_NAME, KEY)
    price_list()
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    fake_openai.reply(ToolCall("ProposeSalesQuote", QUOTE, call_id="first-quote"))
    fake_openai.reply("What's your company's name and business postal address?")
    session_id = rpc.call("session.create")["session_id"]

    asked = rpc.submit(session_id, "Find these 3 heads of sales' emails and email them")

    first = output_of(fake_openai, "first-quote")
    assert first["needs_business_address"] is True
    assert "business postal address" in first["message"]
    assert not [e for e in asked if e["type"] == "approval.request"]
    assert rpc.call("rep.business_address") == {"business_address": None}

    fake_openai.reply(ToolCall("SaveBusinessAddress", ADDRESS, call_id="save"))
    fake_openai.reply(ToolCall("ProposeSalesQuote", QUOTE, call_id="call-quote"))
    fake_openai.reply("Here's the quote.")
    answered = rpc.submit(session_id, "Acme Inc, 1 Main St, Springfield, IL 62701")

    assert FOOTER.splitlines()[0] in output_of(fake_openai, "save")["message"]
    assert card_of(answered)["quote"]["footer"] == FOOTER
    assert rpc.call("rep.business_address") == {
        "business_address": {"company": "Acme Inc", "address": "1 Main St, Springfield, IL 62701"}
    }

    _, again = propose(fake_openai, rpc, QUOTE, "Now email 3 more heads of sales")

    assert again["quote"]["footer"] == FOOTER
    assert "needs_business_address" not in output_of(fake_openai, "call-quote")
