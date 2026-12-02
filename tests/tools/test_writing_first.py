"""SetWritingFirst as the model calls it: "not before 10am" moves only the start of the saved hours
and "nothing after 6pm" only the end; every call says what is saved after it; a run the user's own
words didn't start (a Wake-up) is refused and changes nothing; a call that only reads says so on
the Status line."""

import json
from contextlib import closing

from atlas import bringing, config
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.step_words import step_words
from atlas.tools.writing_first import SCHEMA, set_writing_first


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
    # No number of the user's is saved: the default in force is given apart from it.
    assert said["notifications_a_day"] is None
    assert said["default_notifications_a_day"] == 10
    assert _call({"notifications_a_day": 3})["notifications_a_day"] == 3


def test_the_reply_says_whose_number_and_hours_hold_and_what_the_number_counts() -> None:
    # Live, Atlas left out that 10 was its default and that 3 was the user's, and once said
    # routines and checks count against the number.
    unset = _call({})

    assert "10 a day is Atlas's default at the balanced level; the user hasn't set a number" in str(
        unset["about_the_number"]
    )
    assert "Routines, Open item checks and cards you post in a chat aren't counted" in str(
        unset["about_the_number"]
    )
    assert "No hours are set: you may write to the user first at any hour" in str(
        unset["about_the_hours"]
    )

    theirs = _call({"notifications_a_day": 3, "hours": {"start": "09:00", "end": "22:00"}})

    assert "3 a day is the user's own number" in str(theirs["about_the_number"])
    assert "aren't counted" in str(theirs["about_the_number"])
    assert "The user set 09:00 to 22:00" in str(theirs["about_the_hours"])


def test_at_zero_atlas_says_routines_and_follow_ups_the_user_set_up_still_notify() -> None:
    # The number limits only Atlas's own work: at 0 a routine's card still notifies in the hours.
    said = " ".join(str(SCHEMA["description"]).split())

    assert "only cards you mark urgent will notify them" not in said
    assert (
        "their routines and the follow-ups they set up still notify within their hours: 0 "
        "doesn't quiet those" in said
    )


def test_at_zero_the_reply_itself_says_what_still_notifies() -> None:
    # Live, a description alone left the routines out of Atlas's words at 0.
    at_zero = _call({"notifications_a_day": 0})

    assert "routines and the follow-ups they set up still notify" in str(at_zero["at_zero"])
    assert "at_zero" not in _call({"notifications_a_day": 1})


def test_a_run_the_users_words_didnt_start_is_refused_and_changes_nothing() -> None:
    _nine_to_ten()

    refused = _call({"notifications_a_day": 0, "hours": None}, memory_writes="heard")

    assert refused["success"] is False
    assert "Only the user's own words change when you write to them first" in str(refused["error"])
    assert config.writing_first().saved() == {
        "hours": {"start": "09:00", "end": "22:00"},
        "notifications_a_day": None,
    }
    # Reading what is set is still allowed.
    assert _call({}, memory_writes="heard")["hours"] == {"start": "09:00", "end": "22:00"}


def test_the_status_line_says_save_only_for_a_change() -> None:
    assert step_words("SetWritingFirst", {}).doing.startswith("Checking")
    assert step_words("SetWritingFirst", {"notifications_a_day": 1}).doing.startswith("Saving")
    assert step_words("SetWritingFirst", {"level": "quiet"}).doing.startswith("Saving")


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


def test_a_general_be_quieter_sets_the_level_alone_and_a_number_needs_the_users_own() -> None:
    # Live, "You're bringing me too much, be quieter" read 10 and saved level quiet with 5 a
    # day beside it, so Quiet's default of 3 never held and Atlas called 5 the user's number.
    said = " ".join(str(SCHEMA["description"]).split())
    level = " ".join(str(SCHEMA["parameters"]["properties"]["level"]["description"]).split())

    assert "For too often with no number, first call it" not in said
    assert "For such a complaint with no number, first call it" in said
    assert (
        'For how much you bring in general ("you\'re bringing me too much", "be quieter", '
        '"bring me less", "be more proactive"), pass level alone' in said
    )
    assert (
        "Set notifications_a_day only when the user names a number or complains about the "
        "notifications themselves" in said
    )
    assert "Pass it alone: leave notifications_a_day out" in level


def test_a_number_saved_with_the_level_says_the_levels_default_no_longer_holds() -> None:
    both = _call({"level": "quiet", "notifications_a_day": 5})

    assert "5 a day is the user's own number, so quiet's default of 3 doesn't hold" in str(
        both["about_the_number"]
    )
    assert "call again with notifications_a_day null" in str(both["about_the_number"])
    assert "call again" not in str(_call({"notifications_a_day": 4})["about_the_number"])
