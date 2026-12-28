"""What the user was shown and picked of Atlas's suggestions (`suggestion.shown`,
`suggestion.picked`), and what page.suggest makes of it."""

from contextlib import closing
from datetime import UTC, datetime, timedelta

from atlas.store import suggestion_events
from atlas.store.db import connect
from atlas.store.suggestion_events import Place
from tests.api.rpc import Json, Rpc
from tests.api.test_page_suggestions import (
    DANA_PAGE,
    DANA_PATH,
    NUDGE,
    seed_dana,
    suggestions_asked,
)
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, conversation
from tests.fakes.side_calls import is_page_suggestions_call

ON_DANA: Json = {"kind": "rolodex", "id": DANA_PATH}
LOOK_UP: Json = {
    "icon": "research",
    "label": "Look up Keel Marine's news",
    "ask": "Look up what Keel Marine announced this month.",
}


def stored() -> list[tuple[str, str, str, str, str | None, str | None]]:
    with closing(connect()) as database:
        return database.execute(
            "SELECT event, place_kind, place_id, label, ask, how FROM suggestion_events ORDER BY id"
        ).fetchall()


def shown_before(place: Place, days_ago: int, *labels: str) -> None:
    at = datetime.now(UTC) - timedelta(days=days_ago)
    with closing(connect()) as database:
        suggestion_events.shown(
            database, place, list(labels), day=at.date().isoformat(), now=at.timestamp()
        )


def test_a_visit_s_suggestions_are_recorded_once_under_their_request_key(rpc: Rpc) -> None:
    shown: Json = {"place": ON_DANA, "labels": [NUDGE["label"]], "request_key": "shown-1"}

    assert rpc.call("suggestion.shown", shown) == {}
    assert rpc.call("suggestion.shown", shown) == {}

    assert stored() == [("shown", "rolodex", DANA_PATH, NUDGE["label"], None, None)]


def test_a_pick_is_recorded_with_its_ask_and_how(rpc: Rpc) -> None:
    rpc.call(
        "suggestion.picked",
        {**{k: NUDGE[k] for k in ("label", "ask")}, "place": ON_DANA, "how": "voice"},
    )

    assert stored() == [("picked", "rolodex", DANA_PATH, NUDGE["label"], NUDGE["ask"], "voice")]


def test_a_suggestion_ignored_on_a_page_is_dropped_and_atlas_is_told_not_to_offer_it(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    seed_dana()
    dana = Place("rolodex", DANA_PATH)
    for days_ago in (6, 4, 2):
        shown_before(dana, days_ago, str(NUDGE["label"]))
    fake_openai.reply({"asks": [NUDGE, LOOK_UP]}, when=is_page_suggestions_call)

    assert rpc.call("page.suggest", {"page": DANA_PAGE}) == {"asks": [LOOK_UP]}

    [asked] = suggestions_asked(fake_openai)
    assert f"Ignored, never offer: {NUDGE['label']}" in str(conversation(asked))


def test_a_pick_stops_a_suggestion_being_ignored_and_atlas_is_asked_again(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    seed_dana()
    dana = Place("rolodex", DANA_PATH)
    for days_ago in (6, 4, 2):
        shown_before(dana, days_ago, str(NUDGE["label"]))
    fake_openai.reply({"asks": [LOOK_UP]}, when=is_page_suggestions_call)
    rpc.call("page.suggest", {"page": DANA_PAGE})

    rpc.call(
        "suggestion.picked",
        {"place": ON_DANA, "label": NUDGE["label"], "ask": NUDGE["ask"], "how": "click"},
    )
    fake_openai.reply({"asks": [NUDGE, LOOK_UP]}, when=is_page_suggestions_call)

    assert rpc.call("page.suggest", {"page": DANA_PAGE}) == {"asks": [NUDGE, LOOK_UP]}
    [_, again] = suggestions_asked(fake_openai)
    assert "Ignored, never offer" not in str(conversation(again))


def test_a_list_page_is_its_own_place_by_its_kind_and_title(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    calendar = Place("calendar", "November 2026")
    for days_ago in (6, 4, 2):
        shown_before(calendar, days_ago, "What's on today?")
    on_today: Json = {"icon": "cal", "label": "What's on today?", "ask": "What's on today?"}
    fake_openai.reply({"asks": [on_today]}, when=is_page_suggestions_call)

    page: Json = {"kind": "calendar", "title": "November 2026", "lines": ["Today: Keel renewal"]}
    assert rpc.call("page.suggest", {"page": page}) == {"asks": []}


def test_a_cached_list_page_drops_a_suggestion_once_it_becomes_ignored(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    calendar = Place("calendar", "November 2026")
    with closing(connect()) as database:
        for days_ago in (6, 4):
            at = clock.now - timedelta(days=days_ago)
            suggestion_events.shown(
                database,
                calendar,
                ["What's on today?"],
                day=at.date().isoformat(),
                now=at.timestamp(),
            )
    on_today: Json = {"icon": "cal", "label": "What's on today?", "ask": "What's on today?"}
    fake_openai.reply({"asks": [on_today, LOOK_UP]}, when=is_page_suggestions_call)

    page: Json = {"kind": "calendar", "title": "November 2026", "lines": ["Today: Keel renewal"]}
    assert rpc.call("page.suggest", {"page": page}) == {"asks": [on_today, LOOK_UP]}

    rpc.call(
        "suggestion.shown",
        {
            "place": {"kind": "calendar", "id": "November 2026"},
            "labels": ["What's on today?"],
            "request_key": "shown-day-3",
        },
    )

    assert rpc.call("page.suggest", {"page": page}) == {"asks": [LOOK_UP]}
    assert len(suggestions_asked(fake_openai)) == 1


def kept_answers() -> tuple[int, int]:
    with closing(connect()) as database:
        starters = database.execute("SELECT count(*) FROM day_starters").fetchone()[0]
        pages = database.execute("SELECT count(*) FROM page_suggestions").fetchone()[0]
    return starters, pages


def test_forgetting_a_topic_takes_the_suggestions_naming_it_and_every_kept_answer(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    seed_dana()
    fake_openai.reply({"asks": [NUDGE]}, when=is_page_suggestions_call)
    rpc.call("page.suggest", {"page": DANA_PAGE})
    shown_before(Place("rolodex", DANA_PATH), 1, "Nudge Dana about the Keel renewal")
    shown_before(Place("calendar", "November 2026"), 1, "What's on today?")
    rpc.call(
        "suggestion.picked",
        {
            "place": {"kind": "starters", "id": ""},
            "label": "Draft the breakage plan",
            "ask": "Draft the breakage plan for Dana.",
            "how": "click",
        },
    )
    with closing(connect()) as database:
        database.execute(
            "INSERT INTO day_starters (id, day, user_key, facts, starters, written_at)"
            " VALUES (1, '2026-11-18', 'k', '[]', '{}', 1.0)"
        )
    assert kept_answers() == (1, 1)

    rpc.call("memory.forget", {"text": "Dana"})

    assert [row[3] for row in stored()] == ["What's on today?"]
    assert kept_answers() == (0, 0)
