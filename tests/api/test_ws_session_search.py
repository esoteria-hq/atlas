"""Searching the user's sessions over /ws: matching chat sessions, best first, with snippets."""

from contextlib import closing
from typing import Any

import pytest

from atlas.store.db import connect
from atlas.store.sessions import Message, add_message, create_session
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_openai import FakeOpenAI

NOW = 1_791_558_000.0


def _new_session(fake_openai: FakeOpenAI, rpc: Rpc, text: str, reply: str) -> str:
    fake_openai.reply(reply)
    session_id: str = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, text)
    return session_id


def _search(rpc: Rpc, query: str) -> list[dict[str, Any]]:
    return rpc.call("session.search", {"query": query})["sessions"]


def _marked(snippet: list[dict[str, Any]]) -> str:
    return "".join(f"[{part['text']}]" if part["match"] else part["text"] for part in snippet)


def test_search_returns_matching_chat_sessions_best_match_first_each_with_a_snippet(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    globex = _new_session(
        fake_openai,
        rpc,
        "Draft the Globex follow-up",
        "Done. I mentioned how the Acme renewal went as a reference customer story for them.",
    )
    acme = _new_session(fake_openai, rpc, "How is the Acme renewal going?", "On track for March.")
    _new_session(fake_openai, rpc, "Who signs at Initech?", "Their CFO, Dana.")

    found = rpc.call("session.search", {"query": "acme renewal"})["sessions"]

    assert [(hit["id"], hit["title"], hit["preview"]) for hit in found] == [
        (acme, "", "How is the Acme renewal going?"),
        (globex, "", "Draft the Globex follow-up"),
    ]
    assert _marked(found[0]["snippet"]) == "How is the [Acme] [renewal] going?"
    assert "the [Acme] [renewal] went" in _marked(found[1]["snippet"])
    assert set(found[0]) == {
        "id",
        "title",
        "preview",
        "last_activity_at",
        "last_reply_at",
        "snippet",
        "chat_mode",
        "teammate_id",
    }


def test_a_word_matches_as_the_rep_types_it(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    acme = _new_session(fake_openai, rpc, "How is Acme doing?", "Acme renews in March.")

    found = _search(rpc, "Acm ren")

    assert [hit["id"] for hit in found] == [acme]
    assert _marked(found[0]["snippet"]) == "[Acme] [renews] in March."


def test_search_finds_nothing_when_no_message_has_the_words(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _new_session(fake_openai, rpc, "How is Acme doing?", "Acme renews in March.")

    assert _search(rpc, "Globex") == []


@pytest.mark.parametrize(
    "query", ['"acme', "acme)", "-acme", "acme*", "(acme", "acme:", "^acme", "{acme}", "acme OR"]
)
def test_search_syntax_in_the_query_never_fails_it(
    fake_openai: FakeOpenAI, rpc: Rpc, query: str
) -> None:
    acme = _new_session(fake_openai, rpc, "How is Acme doing?", "Acme renews in March, or so.")

    assert [hit["id"] for hit in _search(rpc, query)] == [acme]


def test_a_query_with_no_words_finds_nothing(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    _new_session(fake_openai, rpc, "How is Acme doing?", "Acme renews in March.")

    assert _search(rpc, '"()*: -') == []


def test_compose_job_and_event_sessions_are_never_found(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    chat = _new_session(fake_openai, rpc, "How is Acme doing?", "Acme renews in March.")
    with closing(connect()) as db:
        for source in ("compose", "job", "event"):
            create_session(db, f"{source}-session", source=source, model="gpt-6-luna", now=NOW)
            add_message(db, f"{source}-session", Message("user", "Draft the Acme reply"), now=NOW)

    assert [hit["id"] for hit in _search(rpc, "acme")] == [chat]


def test_tool_output_is_searched_in_its_first_8k_characters_only(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = _new_session(fake_openai, rpc, "Look up our deals", "Here they are.")
    output = "Initech: stage Contract Sent. " + "x" * 8_200 + " Umbrella: stage Lost."
    with closing(connect()) as db:
        tool_result = Message("tool", output, tool_call_id="call-1", tool_name="crm_deals")
        add_message(db, session_id, tool_result, now=NOW)

    assert [hit["id"] for hit in _search(rpc, "initech")] == [session_id]
    assert _search(rpc, "umbrella") == []


def test_a_blank_query_is_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call("session.search", {"query": ""})

    assert refused.value.code == -32602


def test_a_match_in_a_tools_answer_finds_the_chat_and_shows_none_of_its_json(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = _new_session(fake_openai, rpc, "Book the kickoff", "Booked.")
    answer = '{"approval_id": "3a5c", "kind": "calendar.change"}'
    with closing(connect()) as db:
        tool_result = Message("tool", answer, tool_call_id="call-1", tool_name="EditCalendarEvent")
        add_message(db, session_id, tool_result, now=NOW)

    found = _search(rpc, "calendar")

    assert [hit["id"] for hit in found] == [session_id]
    assert _marked(found[0]["snippet"]) == ""
