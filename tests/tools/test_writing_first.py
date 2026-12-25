"""SetWritingFirst as the model calls it: each phrase moves only its end of the saved hours, and
a run the user's words didn't start changes nothing."""

import json
from contextlib import closing

from atlas import bringing, config
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.writing_first import set_writing_first


def _call(args: JsonObject, memory_writes: str = "full") -> dict[str, object]:
    with closing(connect()) as database:
        context = ToolContext("s-1", MemoryStore(), database, memory_writes=memory_writes)  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values as plain strings
        return json.loads(set_writing_first(args, context))


def _nine_to_ten() -> None:
    config.save_writing_first(
        config.WritingFirst.model_validate({"hours": {"start": "09:00", "end": "22:00"}})
    )


def test_a_new_start_alone_keeps_the_saved_end() -> None:
    _nine_to_ten()

    said = _call({"hours": {"start": "10:00"}})

    assert said["hours"] == {"start": "10:00", "end": "22:00"}
    assert config.writing_first().saved()["hours"] == {"start": "10:00", "end": "22:00"}


def test_a_new_end_alone_keeps_the_saved_start() -> None:
    _nine_to_ten()

    assert _call({"hours": {"end": "18:00"}})["hours"] == {"start": "09:00", "end": "18:00"}


def test_a_start_alone_with_no_hours_saved_ends_at_eight_in_the_evening() -> None:
    assert _call({"hours": {"start": "09:00"}})["hours"] == {"start": "09:00", "end": "20:00"}


def test_a_call_with_nothing_to_change_says_what_is_saved() -> None:
    _nine_to_ten()

    said = _call({})

    assert said["hours"] == {"start": "09:00", "end": "22:00"}
    assert said["notifications_a_day"] is None
    assert said["default_notifications_a_day"] == 10
    assert _call({"notifications_a_day": 3})["notifications_a_day"] == 3


def test_a_run_the_users_words_didnt_start_is_refused_and_changes_nothing() -> None:
    _nine_to_ten()

    refused = _call({"notifications_a_day": 0, "hours": None}, memory_writes="heard")

    assert refused["success"] is False
    assert "Only the user's own words change when you write to them first" in str(refused["error"])
    assert config.writing_first().saved() == {
        "hours": {"start": "09:00", "end": "22:00"},
        "notifications_a_day": None,
    }
    assert _call({}, memory_writes="heard")["hours"] == {"start": "09:00", "end": "22:00"}


def test_the_level_is_saved_and_said_and_sets_the_default_number() -> None:
    assert _call({})["level"] == "balanced"

    quiet = _call({"level": "quiet"})

    assert quiet["level"] == "quiet"
    assert quiet["default_notifications_a_day"] == 3
    assert "3 a day is Atlas's default at the quiet level" in str(quiet["about_the_number"])
    assert bringing.level() == "quiet"
    assert _call({"level": "eager"})["default_notifications_a_day"] == 20


def test_a_level_from_a_run_the_users_words_didnt_start_is_refused() -> None:
    refused = _call({"level": "eager"}, memory_writes="heard")

    assert refused["success"] is False
    assert bringing.level() == "balanced"


def test_an_unknown_level_is_refused_and_changes_nothing() -> None:
    refused = _call({"level": "loud", "notifications_a_day": 4})

    assert refused["success"] is False
    assert bringing.level() == "balanced"
    assert config.writing_first().notifications_a_day is None
