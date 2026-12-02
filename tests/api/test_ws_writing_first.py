"""SetWritingFirst over /ws: what the user says in their chat about Atlas writing to them first
("you check in too much", "not before 9am") is saved as config.yaml's `writing_first:` and kept
there; a field left out keeps what was saved and null clears it. A run the user's words didn't
start is refused: tests/tools/test_writing_first.py."""

from atlas import bringing, config
from tests.api.rpc import Rpc
from tests.api.tool_runs import tool_output
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def set_writing_first(arguments: dict[str, object], call_id: str) -> ToolCall:
    return ToolCall(
        "CallDynamicTool",
        {"namespace": "atlas", "toolName": "SetWritingFirst", "arguments": arguments},
        call_id=call_id,
    )


def say(fake_openai: FakeOpenAI, rpc: Rpc, words: str, arguments: dict[str, object]) -> None:
    fake_openai.reply(set_writing_first(arguments, words))
    fake_openai.reply("Done.")
    rpc.submit(rpc.call("session.create")["session_id"], words)


def saved(fake_openai: FakeOpenAI, words: str) -> dict[str, object]:
    """The reply's saved values, without the lines it has Atlas say (tests/tools)."""
    output = tool_output(fake_openai, words)
    return {
        name: output[name]
        for name in ("hours", "notifications_a_day", "default_notifications_a_day")
    }


def test_the_users_hours_and_number_are_saved_and_kept(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    say(
        fake_openai,
        rpc,
        "You check in too much, and never before 9am",
        {"hours": {"start": "09:00", "end": "20:00"}, "notifications_a_day": 3},
    )

    assert saved(fake_openai, "You check in too much, and never before 9am") == {
        "hours": {"start": "09:00", "end": "20:00"},
        "notifications_a_day": 3,
        "default_notifications_a_day": 10,
    }
    assert config.writing_first().saved() == {
        "hours": {"start": "09:00", "end": "20:00"},
        "notifications_a_day": 3,
    }
    assert bringing.notifications_a_day() == 3


def test_a_field_left_out_keeps_what_was_saved_and_null_clears_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    say(fake_openai, rpc, "Not before 9am", {"hours": {"start": "09:00", "end": "20:00"}})
    say(fake_openai, rpc, "Stop pinging me so often", {"notifications_a_day": 4})
    say(fake_openai, rpc, "Any hour is fine now", {"hours": None})

    assert saved(fake_openai, "Stop pinging me so often") == {
        "hours": {"start": "09:00", "end": "20:00"},
        "notifications_a_day": 4,
        "default_notifications_a_day": 10,
    }
    assert saved(fake_openai, "Any hour is fine now") == {
        "hours": None,
        "notifications_a_day": 4,
        "default_notifications_a_day": 10,
    }


def test_hours_that_start_and_end_together_are_refused(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    say(fake_openai, rpc, "Only at 9", {"hours": {"start": "09:00", "end": "09:00"}})

    assert "start and an end that differ" in tool_output(fake_openai, "Only at 9")["error"]
    assert config.writing_first().hours is None


def test_be_quieter_sets_the_level_alone_and_its_default_number_holds(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    words = "You're bringing me too much, be quieter"
    say(fake_openai, rpc, words, {"level": "quiet"})

    assert saved(fake_openai, words) == {
        "hours": None,
        "notifications_a_day": None,
        "default_notifications_a_day": 3,
    }
    assert "3 a day is Atlas's default at the quiet level" in str(
        tool_output(fake_openai, words)["about_the_number"]
    )
    assert config.writing_first().notifications_a_day is None
    assert bringing.notifications_a_day() == 3
