"""A Subagent of a task whose user paid a Sales quote may use Atlas's own lookups within it: its
assignment names the quote's covered lookups and what is left of each, from the server's records.
Without a paid quote the Subagent gets none of Atlas's lookups."""

from contextlib import closing

import pytest

from atlas.integrations.blitz import KEY_NAME
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog
from tests.api.rpc import Json, Rpc
from tests.api.sales_quotes import price_list, propose, replied
from tests.api.slack_cards import decide
from tests.api.woken_runs import tell
from tests.fakes.fake_blitz import KEY
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call

QUOTE = {"who": "Acme's sales team", "lines": [{"step": "work_emails", "most": 25}]}
SPAWN = {
    "subagent_type": "executor",
    "description": "Acme's sales emails",
    "prompt": "Find the work emails of Acme's sales team and report them.",
}


@pytest.fixture(autouse=True)
def switched_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(KEY_NAME, KEY)
    price_list()


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _parent(body: Json) -> bool:
    return not _child(body) and not is_side_call(body)


def _offered(rpc: Rpc) -> set[str]:
    """Every capability the Subagent's session may use: its permitted catalog."""
    [child] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    with closing(connect()) as database:
        catalog = frozen_tool_catalog(database, child["session_id"])
    return {tool["name"] for tool in catalog}


def test_a_subagent_of_a_paid_task_hears_the_quotes_lookups_and_gets_atlas_lookups(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id, card = propose(fake_openai, rpc, QUOTE, "Find the work emails of Acme's sales team")
    fake_openai.reply(ToolCall("Task", SPAWN))
    fake_openai.reply("A subagent is on it.")
    answered = Hold()
    fake_openai.reply(answered, "Found them.", when=_child)
    fake_openai.reply(tell("The subagent found them."))

    decide(rpc, card, "approve")
    replied(rpc, session_id, "A subagent is on it.")
    answered.release()
    replied(rpc, session_id, "The subagent found them.")

    child = next(body for body in fake_openai.requests if _child(body))
    assert "within the parent task's accepted quote and its remaining limits" in prompt_sent(child)
    assert f"Accepted quote {card['id']} for Acme's sales team:" in prompt_sent(child)
    assert "work_emails up to 25, 25 left" in prompt_sent(child)
    assert "FindProspectEmails" in _offered(rpc)


def test_without_a_paid_quote_a_subagent_gets_no_atlas_lookups(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(ToolCall("Task", SPAWN), when=_parent)
    fake_openai.reply("A subagent is on it.", when=_parent)
    answered = Hold()
    fake_openai.reply(answered, "Found nothing.", when=_child)
    fake_openai.reply(tell("It found nothing."), when=_parent)
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Find the work emails of Acme's sales team")
    answered.release()
    replied(rpc, session_id, "It found nothing.")

    child = next(body for body in fake_openai.requests if _child(body))
    assert "accepted quote" not in prompt_sent(child)
    assert not {"FindProspectEmails", "ReadPartnerPerson"} & _offered(rpc)
