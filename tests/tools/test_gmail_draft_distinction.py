"""Distinguishing mailbox drafts (SaveEmailDraft) from send-approval cards (DraftExternalMessage):
asking to draft or save an email/reply without asking to send saves a real mailbox draft via
SaveEmailDraft, while asking to send an email or message prepares a DraftExternalMessage card."""

import json
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.harness import chat_sections, sending_prompt
from atlas.memory.store import MemoryStore
from atlas.skills import catalog
from atlas.store.db import connect
from atlas.tools.discovery_tools import get_dynamic_tools
from atlas.tools.registry import (
    BACKGROUND_TYPES,
    SUBAGENT_TYPES,
    ToolContext,
    definitions,
    description_of,
    subagent_manifest,
)
from atlas.tools.tool_context import CatalogContext, RunContext


@pytest.fixture
def chat_context() -> Iterator[ToolContext]:
    tools = definitions("chat")
    with closing(connect()) as database:
        yield ToolContext(
            "draft-distinction",
            MemoryStore(),
            database,
            run_state=RunContext(trigger="chat"),
            catalog=CatalogContext(
                tool_catalog=tools, offered=frozenset(tool["name"] for tool in tools)
            ),
        )


def _search(query: str, context: ToolContext, limit: int = 5) -> list[str]:
    result = json.loads(get_dynamic_tools({"query": query, "limit": limit}, context))
    return [tool["name"] for tool in result["tools"]]


def test_chat_prompt_routes_draft_without_send_to_save_email_draft() -> None:
    never_send = chat_sections.NEVER_SEND

    assert "means a DraftExternalMessage card, not a Gmail or Outlook draft" not in never_send
    assert "SaveEmailDraft only to save a draft they asked to keep in their mailbox" not in (
        never_send
    )
    assert "SaveEmailDraft" in never_send
    assert "GetDynamicTools" in never_send and "email" in never_send
    assert "draft a reply" in never_send
    assert "DraftExternalMessage" in never_send
    assert "Draft by default, even when they asked you to send" in never_send
    assert "A declined, unapproved, or expired send is final." in never_send


def test_sending_prompt_distinguishes_email_drafts_from_send_cards() -> None:
    sending = sending_prompt.SENDING

    assert "SaveEmailDraft" in sending
    assert "draft a reply" in sending
    assert "GetDynamicTools" in sending
    assert "Draft by default, even when they asked you to send" in sending
    assert "DraftExternalMessage" in sending


def test_save_email_draft_description_covers_draft_without_send() -> None:
    described = description_of("SaveEmailDraft") or ""

    assert "Use it only when the user asked to keep a draft in their mailbox" not in described
    assert "draft a reply" in described
    assert "without asking to send" in described
    assert "DraftExternalMessage" in described


def test_draft_external_message_description_points_non_send_email_drafts_to_save_email_draft() -> (
    None
):
    described = description_of("DraftExternalMessage") or ""

    assert "use it only to keep a draft in their mailbox" not in described
    assert "SaveEmailDraft" in described
    assert "GetDynamicTools" in described
    assert "without asking to send" in described


def test_send_on_behalf_skill_distinguishes_mailbox_drafts_from_send_cards() -> None:
    skill = next(
        s for s in catalog.catalog() if s.origin == "bundled" and s.name == "send-on-behalf"
    )
    text = catalog.read_member(skill.directory, "SKILL.md").decode()

    assert "means an DraftExternalMessage card, not a Gmail or Outlook draft" not in text
    assert "means a DraftExternalMessage card, not a Gmail or Outlook draft" not in text
    assert (
        "Call SaveEmailDraft only to save a draft they asked to keep in their mailbox" not in text
    )
    assert "SaveEmailDraft" in text
    assert "GetDynamicTools" in text
    assert "DraftExternalMessage" in text


@pytest.mark.parametrize(
    ("query", "max_rank"),
    [
        ("gmail draft", 1),
        ("outlook draft", 1),
        ("mailbox draft", 1),
        ("save email draft", 3),
        ("draft a reply", 3),
        ("draft email", 3),
        ("draft reply to email", 3),
    ],
)
def test_get_dynamic_tools_surfaces_save_email_draft_for_draft_queries(
    query: str, max_rank: int, chat_context: ToolContext
) -> None:
    found = _search(query, chat_context)

    assert "SaveEmailDraft" in found[:max_rank], (query, found)


@pytest.mark.parametrize("namespace", ["email", "gmail", "outlook"])
def test_get_dynamic_tools_email_namespaces_expose_save_email_draft(
    namespace: str, chat_context: ToolContext
) -> None:
    payload = json.loads(get_dynamic_tools({"namespace": namespace}, chat_context))
    by_name = {tool["name"]: tool for tool in payload["tools"]}

    assert "SaveEmailDraft" in by_name
    assert "without asking to send" in by_name["SaveEmailDraft"]["description"]


def test_get_dynamic_tools_still_surfaces_draft_external_message_for_slack_reply(
    chat_context: ToolContext,
) -> None:
    assert "DraftExternalMessage" in _search("reply on Slack", chat_context, limit=3)


def test_save_email_draft_stays_out_of_subagents_and_background_runs() -> None:
    for kind in (*SUBAGENT_TYPES, *BACKGROUND_TYPES):
        assert "SaveEmailDraft" not in subagent_manifest(kind).gives, kind
