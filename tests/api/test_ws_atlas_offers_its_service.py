"""What Atlas is told of its own service, at the engine's socket: a Profile with Atlas's lookups
switched on is offered the tools and using-guides that do it, and no line of its prompt speaks of
the service or of Atlas mailboxes, with or without its Atlas-supplied workspace; one without them
hears nothing of the service and is offered none of it. A request naming the user's own tools
runs on them, Stacked, as before. Discovery links each new tool to its using-guide. A Subagent's
instructions say nothing of the service: its assignment says what its task's quote covers."""

from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.integrations.blitz import KEY_NAME
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog
from tests.api.app_sign_ins import connect_app
from tests.api.prompt_lists import skill_list
from tests.api.rpc import Rpc
from tests.api.sales_quotes import GRANT, price_list, propose, replied
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.test_ws_atlas_mailboxes import give_workspace
from tests.api.tool_runs import describe_tools, skill_names, tool_output
from tests.api.woken_runs import tell
from tests.fakes.fake_blitz import KEY as BLITZ_KEY
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent
from tests.fakes.mcp_vendors import serve_hunter_tools
from tests.fakes.side_calls import is_side_call

type Json = dict[str, Any]

PAID_SERVICE = "paid sales service"
TOOLS = {
    "ProposeSalesQuote",
    "SaveBusinessAddress",
    "FindProspectCompanies",
    "FindProspects",
    "FindProspectEmails",
    "FindProspectPhones",
}
GUIDES = {
    "using-sales-quotes",
    "using-atlas-lookups",
    "using-business-address",
    "using-atlas-mailboxes",
}


def switch_on(
    monkeypatch: pytest.MonkeyPatch, fake_instantly: FakeInstantly, *, mailboxes: bool
) -> None:
    """The server holds Esoteria's Blitz key and a price list, the Profile its Blitz share; with
    `mailboxes`, the price list prices Atlas mailboxes and the Profile has its Atlas-supplied
    workspace."""
    monkeypatch.setenv(KEY_NAME, BLITZ_KEY)
    price_list(mailboxes=mailboxes)
    if mailboxes:
        give_workspace(fake_instantly)


def told(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, set[str]]:
    """A new chat's system prompt and the tools it is offered."""
    fake_openai.reply("Hi.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Hi")
    with closing(connect()) as database:
        offered = {tool["name"] for tool in frozen_tool_catalog(database, session_id)}
    return prompt_sent(fake_openai.requests[-1]), offered


def catalog(prompt: str) -> str:
    """The chat's <dynamic_tool_catalog>, where its tools beyond the 21 always sent are listed."""
    return prompt[prompt.index("<dynamic_tool_catalog>") : prompt.index("</dynamic_tool_catalog>")]


def listed_skills(prompt: str) -> set[str]:
    """The names the prompt's skill list gives, one line each."""
    return set(skill_names(skill_list(prompt)))


def test_a_chat_with_atlas_lookups_finds_the_service_in_its_catalog_and_hears_no_lines_of_it(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_instantly: FakeInstantly,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    switch_on(monkeypatch, fake_instantly, mailboxes=True)

    prompt, offered = told(fake_openai, rpc)

    # v2 leaves the paid service's lines out until the service ships
    # (.scratch/atlas-harness-v2/spec.md, Out of Scope); its tools are in the chat's catalog.
    said = prompt.replace(skill_list(prompt), "")
    assert PAID_SERVICE not in said and "Atlas mailboxes" not in said
    assert "ProposeSalesQuote" in catalog(prompt)
    assert offered >= TOOLS
    # Atlas's own service needs no connection of the user's, so its guides are listed with none
    # connected; its Instantly workspace isn't the user's, so using-instantly isn't, and nor is
    # using-connected-apps, which comes with the user's first app.
    assert {name for name in listed_skills(prompt) if name.startswith("using-")} == GUIDES


def test_a_chat_without_its_atlas_supplied_workspace_hears_nothing_of_atlas_mailboxes(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_instantly: FakeInstantly,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    switch_on(monkeypatch, fake_instantly, mailboxes=False)

    prompt, offered = told(fake_openai, rpc)

    said = prompt.replace(skill_list(prompt), "")
    assert PAID_SERVICE not in said and "Atlas mailboxes" not in said
    assert offered >= TOOLS


def test_a_profile_without_atlas_lookups_hears_nothing_of_atlas_own_service(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    prompt, offered = told(fake_openai, rpc)

    assert PAID_SERVICE not in prompt
    assert "Atlas mailboxes" not in prompt
    assert "ProposeSalesQuote" not in prompt
    assert TOOLS.isdisjoint(offered)
    assert GUIDES.isdisjoint(listed_skills(prompt))


def test_a_subagents_instructions_say_nothing_of_atlas_own_service(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_instantly: FakeInstantly,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    switch_on(monkeypatch, fake_instantly, mailboxes=True)
    job = "Find the heads of sales at Acme"

    def parent(body: Json) -> bool:
        return "Your assignment:" not in prompt_sent(body) and not is_side_call(body)

    def subagent(body: Json) -> bool:
        return f"Your assignment: {job}" in prompt_sent(body)

    spawn = {"subagent_type": "executor", "description": "Subagent", "prompt": job}
    quote = {"who": "Acme's heads of sales", "lines": [{"step": "people", "most": 5}]}
    session_id, card = propose(fake_openai, rpc, quote, "Find Acme's heads of sales")
    fake_openai.reply(ToolCall("Task", spawn), when=parent)
    fake_openai.reply("A subagent is finding them.", when=parent)
    answered = Hold()
    fake_openai.reply(answered, "Found two.", when=subagent)
    fake_openai.reply(tell("It found two."), when=parent)
    decide(rpc, card, "approve")
    replied(rpc, session_id, "A subagent is finding them.")
    answered.release()
    replied(rpc, session_id, "It found two.")

    prompt = next(prompt_sent(r) for r in fake_openai.requests if subagent(r))
    assert PAID_SERVICE not in prompt
    assert "ProposeSalesQuote" not in prompt


def test_discovery_links_each_of_atlas_own_tools_to_its_using_guide(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_instantly: FakeInstantly,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    switch_on(monkeypatch, fake_instantly, mailboxes=True)

    described = describe_tools(fake_openai, rpc, *sorted(TOOLS))

    assert {name: tool["usage_guide"] for name, tool in described.items()} == {
        "ProposeSalesQuote": "using-sales-quotes",
        "SaveBusinessAddress": "using-business-address",
        "FindProspectCompanies": "using-atlas-lookups",
        "FindProspects": "using-atlas-lookups",
        "FindProspectEmails": "using-atlas-lookups",
        "FindProspectPhones": "using-atlas-lookups",
    }


def test_a_request_naming_the_reps_own_tool_runs_on_it_with_no_quote(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_instantly: FakeInstantly,
    fake_hunter: FakeMcpVendor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    switch_on(monkeypatch, fake_instantly, mailboxes=True)
    serve_hunter_tools(fake_hunter)
    connect_app(rpc, browser, fake_hunter, VendorUser("rep@acme.com", name="Rep", team="1001"))
    fake_hunter.requests.clear()
    start = {"app": "hunter", "action": "Start-Sequence", "arguments": {"id": "42"}}
    fake_openai.reply(ToolCall("RunAppAction", start, call_id="start"))
    fake_openai.reply("Your Hunter sequence is ready for review.")

    rpc.submit(rpc.call("session.create")["session_id"], "Start my Hunter sequence 42.")

    [card] = rpc.call("approval.list")["cards"]
    assert card["id"] == tool_output(fake_openai, "start")["approval_id"]
    # Only the free read that names the sequence on its launch card runs before the yes.
    read = [("Get-Sequence", {"id": "42"})]
    assert fake_hunter.tool_calls == read
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert fake_hunter.tool_calls == [*read, ("Start-Sequence", {"id": "42"})]
    assert rpc.call("approval.list")["cards"] == []
    assert rpc.call("balance.read")["available_micro_usd"] == GRANT
