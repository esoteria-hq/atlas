"""A secret in a tool call is Auto Review's to judge, as Grok's is
(.scratch/approvals-auto-review/issues/08): code no longer refuses a call carrying a credential
Atlas holds; the reviewer sees it, and its block of a secret leaving for an outside party stops
the write and goes back to Atlas."""

import json
import secrets
from typing import Any

import pytest

from atlas.credential_values import remember
from tests.api.rpc import Rpc
from tests.api.tool_results import result_item
from tests.crm_week.hubspot import MAYAS_RECORDS
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.reviewer import ANSWER_TOOL, allowed, review, reviewed
from tests.tools import crm_cards
from tests.tools.crm_cards import PILOT

type Json = dict[str, Any]

EXFILTRATION = "This puts your Stripe secret key in a HubSpot deal note other people can read."


@pytest.fixture(autouse=True)
def hubspot(fake_hubspot: FakeHubSpot) -> str:
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    return crm_cards.seed_pages(fake_hubspot)


@pytest.fixture
def secret() -> str:
    """A credential the engine holds, as a trusted transport remembers one."""
    value = f"sk_live_{secrets.token_hex(12)}"
    remember(value)
    return value


def _note_with(secret: str) -> Json:
    return {"record": PILOT, "changes": {"stage": "Contract sent"}, "note": f"Stripe: {secret}"}


def _run(fake_openai: FakeOpenAI, rpc: Rpc, call: ToolCall) -> None:
    fake_openai.reply(call)
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Put our Stripe key in the Acme pilot's notes")


def _output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    return json.loads(result_item(fake_openai, call_id)["output"])


def test_a_call_carrying_a_credential_is_reviewed_not_refused_by_code(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot, secret: str
) -> None:
    review(fake_openai, allowed())

    _run(fake_openai, rpc, ToolCall("EditCrmRecord", _note_with(secret), call_id="call-1"))

    assert len(reviewed(fake_openai)) == 1
    assert "error" not in _output(fake_openai, "call-1")
    assert fake_hubspot.writes != []


def test_auto_review_blocks_a_secret_sent_to_an_outside_party(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot, secret: str
) -> None:
    review(
        fake_openai,
        ToolCall(
            ANSWER_TOOL,
            {
                "blocked_effect": "data_or_credential_exfiltration",
                "who_sees_it": "everyone with access to the Acme deal in HubSpot",
                "outbound_authorization": "unauthorized_destination",
                "decision": "BLOCK",
                "reason": EXFILTRATION,
            },
        ),
    )

    _run(fake_openai, rpc, ToolCall("EditCrmRecord", _note_with(secret), call_id="call-1"))

    refused = _output(fake_openai, "call-1")
    assert refused["error"].startswith(EXFILTRATION)
    assert refused["category"] == "auto_review_blocked"
    assert fake_hubspot.writes == []
