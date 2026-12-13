"""Atlas recalls earlier sessions with `SearchPastChats`."""

from datetime import UTC, datetime

import pytest

from atlas.store.session_search import Window
from atlas.tools import session_search as session_search_tool
from tests.api.offered import offered_in_chat
from tests.api.rpc import Rpc
from tests.api.session_search_cases import (
    NO_MATCH,
    SCROLL_HINT,
    message_ids,
    past_session,
    search,
    stored_session,
)
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


def test_a_query_finds_a_past_session_with_the_messages_around_its_match(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    acme = past_session(
        fake_openai,
        rpc,
        ("What did we decide about Acme's pricing?", "$40 a seat, 10% off for two years."),
    )
    asked, answered = message_ids(rpc, acme)

    result = search(fake_openai, rpc, {"query": "Acme pricing"})

    at = "2026-10-09 15:00 UTC"
    assert result == {
        "success": True,
        "mode": "discover",
        "query": "Acme pricing",
        "results": [
            {
                "session_id": acme,
                "when": at,
                "source": "chat",
                "title": None,
                "matched_role": "user",
                "match_message_id": asked,
                "snippet": "What did we decide about >>>Acme<<<'s >>>pricing<<<?",
                "bookend_start": [],
                "messages": [
                    {
                        "id": asked,
                        "role": "user",
                        "content": "What did we decide about Acme's pricing?",
                        "timestamp": at,
                        "anchor": True,
                    },
                    {
                        "id": answered,
                        "role": "assistant",
                        "content": "$40 a seat, 10% off for two years.",
                        "timestamp": at,
                    },
                ],
                "bookend_end": [],
                "messages_before": 0,
                "messages_after": 1,
                "detail": "full",
            }
        ],
        "count": 1,
        "hint": SCROLL_HINT,
    }
    _, calls_search, answers = fake_openai.requests
    assert [tool["name"] for tool in calls_search["tools"]] == offered_in_chat()
    assert answers["tools"] == calls_search["tools"]


def test_only_the_best_match_comes_with_its_context_the_rest_with_their_matching_message(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    asks = [
        "Acme?",
        "How is Acme doing?",
        "How is Acme doing since the reorg?",
        "How is Acme doing since the reorg and the new CFO joined in May?",
    ]
    sessions = [past_session(fake_openai, rpc, (ask, "Fine.")) for ask in asks]

    result = search(fake_openai, rpc, {"query": "acme"})

    assert [hit["session_id"] for hit in result["results"]] == sessions[:3]
    assert [hit["detail"] for hit in result["results"]] == ["full", "compact", "compact"]
    top, second, _ = result["results"]
    assert [m["content"] for m in top["messages"]] == ["Acme?", "Fine."]
    assert second["bookend_start"] == second["bookend_end"] == []
    assert second["messages"] == [
        {
            "id": message_ids(rpc, sessions[1])[0],
            "role": "user",
            "content": "How is Acme doing?",
            "timestamp": "2026-10-09 15:00 UTC",
            "anchor": True,
        }
    ]
    assert (second["messages_before"], second["messages_after"]) == (0, 1)
    assert result["count"] == 3


def test_the_number_of_sessions_found_is_between_one_and_ten(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    for n in range(11):
        past_session(fake_openai, rpc, (f"Acme call number {n}", "Noted."))

    counts = [
        search(fake_openai, rpc, {"query": "acme", "limit": limit})["count"]
        for limit in (0, 2, 50, "five")
    ]

    assert counts == [1, 2, 10, 3]


def test_the_best_match_shows_five_messages_either_side_and_the_sessions_first_and_last_words(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    long_note = "Long notes: " + "pilot " * 1000
    exchanges = [(f"Point {n}", f"Noted {n}.") for n in range(1, 13)]
    exchanges[0] = ("Point 1", long_note)
    exchanges[6] = ("What did we promise Initech?", "A pilot by June.")
    exchanges[7] = ("Point 8", long_note)
    session_id = past_session(fake_openai, rpc, *exchanges)

    [hit] = search(fake_openai, rpc, {"query": "promise Initech"})["results"]

    contents = {key: [m["content"][:12] for m in hit[key]] for key in ("bookend_start", "messages")}
    assert contents == {
        "bookend_start": ["Point 1", "Long notes: ", "Point 2"],
        "messages": [
            "Noted 4.",
            "Point 5",
            "Noted 5.",
            "Point 6",
            "Noted 6.",
            "What did we ",
            "A pilot by J",
            "Point 8",
            "Long notes: ",
            "Point 9",
            "Noted 9.",
        ],
    }
    assert [m["content"] for m in hit["bookend_end"]] == ["Noted 11.", "Point 12", "Noted 12."]
    assert (hit["messages_before"], hit["messages_after"]) == (5, 5)
    assert hit["match_message_id"] == message_ids(rpc, session_id)[12]
    [anchor] = [m for m in hit["messages"] if m.get("anchor")]
    assert anchor["content"] == "What did we promise Initech?"
    window_note, bookend_note = hit["messages"][8], hit["bookend_start"][1]
    assert window_note["content"] == long_note[:4000] + "…"
    assert bookend_note["content"] == long_note[:1200] + "…"
    for note in (window_note, bookend_note):
        assert (note["content_truncated"], note["original_content_chars"]) == (True, 6012)


def test_every_source_is_searched_and_job_sessions_rank_below_the_reps_own(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    yesterday = 1_791_451_800.0
    stored_session("job-1", "job", ("user", "Daily check: Priya Priya Priya"), now=yesterday)
    chat = past_session(
        fake_openai, rpc, ("Did Priya answer the pricing email we sent on Tuesday?", "Not yet.")
    )
    stored_session(
        "compose-1",
        "compose",
        ("user", "Draft a reply to Priya"),
        ("assistant", "Hi Priya, thanks for the note."),
        now=yesterday,
    )
    stored_session("event-1", "event", ("user", "Priya replied to the Acme thread"), now=yesterday)

    result = search(fake_openai, rpc, {"query": "priya", "limit": 4})

    found = [(hit["session_id"], hit["source"], hit["title"]) for hit in result["results"]]
    assert found == [
        ("compose-1", "compose", None),
        ("event-1", "event", None),
        (chat, "chat", None),
        ("job-1", "job", None),
    ]
    assert result["results"][0]["when"] == "2026-10-08 09:30 UTC"
    assert result["results"][0]["messages"][1]["content"] == "Hi Priya, thanks for the note."


def test_the_current_session_is_left_out(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    earlier = past_session(fake_openai, rpc, ("Send Priya the deck", "Sent for approval."))
    current = past_session(fake_openai, rpc, ("What did Priya ask for?", "A pilot."))

    result = search(fake_openai, rpc, {"query": "priya"}, session_id=current)

    assert [hit["session_id"] for hit in result["results"]] == [earlier]


def test_messages_an_edit_replaced_are_not_found(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id = past_session(fake_openai, rpc, ("Send Priya the deck", "Sent for approval."))
    fake_openai.reply("Sent for approval.")
    rpc.call(
        "prompt.submit",
        {
            "session_id": session_id,
            "text": "Send Dana the deck",
            "truncate_before_message_id": message_ids(rpc, session_id)[0],
            "confirm_truncate": True,
        },
    )
    rpc.events_until_complete()

    result = search(fake_openai, rpc, {"query": "priya"})

    assert result == {
        "success": True,
        "mode": "discover",
        "query": "priya",
        "results": [],
        "count": 0,
        "message": NO_MATCH,
    }


def test_a_query_takes_the_or_not_phrase_and_prefix_the_hint_offers(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    acme = past_session(fake_openai, rpc, ("Acme wants a deployment plan", "Drafted it."))
    globex = past_session(fake_openai, rpc, ("Globex signed the pricing page", "Great news."))
    both = past_session(fake_openai, rpc, ("Compare Acme and Globex pricing", "They differ by $5."))
    asking: str = rpc.call("session.create")["session_id"]

    def found(query: str) -> set[str]:
        result = search(fake_openai, rpc, {"query": query, "limit": 10}, session_id=asking)
        return {hit["session_id"] for hit in result["results"]}

    assert found("Acme OR Globex") == {acme, globex, both}
    assert found("Acme NOT Globex") == {acme}
    assert found('"pricing page"') == {globex}
    assert found("deploy*") == {acme}
    assert found("Acme or Globex") == set()
    assert found("OR Acme NOT") == {acme, both}
    assert found("Globex OR NOT Acme") == {globex}


def test_a_query_holding_a_nul_character_still_searches(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    acme = past_session(fake_openai, rpc, ("Acme wants a deployment plan", "Drafted it."))

    found = search(fake_openai, rpc, {"query": "Acme\x00 deployment"})

    assert found["success"] is True
    assert [hit["session_id"] for hit in found["results"]] == [acme]


def test_no_arguments_browses_the_most_recent_sessions_of_every_source_but_the_current_one(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    def at(minute: int) -> datetime:
        return datetime(2026, 10, 9, 15, minute, tzinfo=UTC)

    stored_session("job-1", "job", ("user", "Daily pipeline check"), now=at(0).timestamp() - 3600)
    brief = (
        "Brief me on Acme:\n\n- who signs\n- when it renews   and what changed since our last call"
    )
    acme = past_session(fake_openai, rpc, (brief, "Here is the brief."))
    stored_session("event-1", "event", ("user", "Priya replied"), now=at(10).timestamp())
    clock.now = at(20)
    globex = past_session(fake_openai, rpc, ("Draft the Globex follow-up", "Done."))
    clock.now = at(30)
    fake_openai.reply("Shorter.")
    rpc.submit(acme, "Shorter please")
    clock.now = at(40)

    result = search(fake_openai, rpc, {})
    more = search(fake_openai, rpc, {"limit": 10})

    assert result == {
        "success": True,
        "mode": "browse",
        "results": [
            {
                "session_id": acme,
                "title": None,
                "source": "chat",
                "started_at": "2026-10-09 15:00 UTC",
                "last_active": "2026-10-09 15:30 UTC",
                "message_count": 4,
                "preview": "Brief me on Acme: - who signs - when it renews and what chan…",
            },
            {
                "session_id": globex,
                "title": None,
                "source": "chat",
                "started_at": "2026-10-09 15:20 UTC",
                "last_active": "2026-10-09 15:20 UTC",
                "message_count": 2,
                "preview": "Draft the Globex follow-up",
            },
            {
                "session_id": "event-1",
                "title": None,
                "source": "event",
                "started_at": "2026-10-09 15:10 UTC",
                "last_active": "2026-10-09 15:10 UTC",
                "message_count": 1,
                "preview": "Priya replied",
            },
        ],
        "count": 3,
        "message": (
            "Showing 3 most recent sessions. Pass a query= to search, or "
            "session_id+around_message_id to scroll."
        ),
    }
    assert [hit["session_id"] for hit in more["results"]][1:] == [
        acme,
        globex,
        "event-1",
        "job-1",
    ]


def test_a_top_match_with_an_empty_context_window_does_not_crash(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    acme = past_session(fake_openai, rpc, ("Newsletter preferences?", "Daily digest."))

    def empty_window(*_args: object, **_kwargs: object) -> Window:
        return Window((), 0, 0)

    monkeypatch.setattr(session_search_tool, "messages_around", empty_window)

    result = search(fake_openai, rpc, {"query": "newsletter"})

    assert result["success"] is True
    assert result["count"] == 1
    top = result["results"][0]
    assert top["session_id"] == acme
    assert top["messages"] == []
    assert top["bookend_start"] == []
    assert top["bookend_end"] == []
