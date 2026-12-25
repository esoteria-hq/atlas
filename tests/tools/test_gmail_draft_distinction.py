"""Distinguishing mailbox drafts (SaveEmailDraft) from send-approval cards (DraftExternalMessage):
asking to draft or save an email/reply without asking to send saves a real mailbox draft via
SaveEmailDraft, while asking to send an email or message prepares a DraftExternalMessage card."""

import json
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.discovery_tools import get_dynamic_tools
from atlas.tools.registry import (
    BACKGROUND_TYPES,
    SUBAGENT_TYPES,
    ToolContext,
    definitions,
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
