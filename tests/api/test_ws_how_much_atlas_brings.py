"""How much Atlas brings, said in the user's chat (.scratch/proactivity-lessons/spec.md, The page):
a general ask ("be quieter", "bring me less stuff", "be more proactive") is the level, set with
SetWritingFirst, and never a Preference, since the Decision model reads every Preference as the
user's rule and a general "bring less" there kept a buyer's email asleep (live, 2026-11-19). An ask
about one topic, person or kind ("stop telling me about podcast invitations") is a Preference, and
a Preference saved in the user's chat names the lessons it may override, to be removed in the same
turn."""

import json
from datetime import UTC, date, datetime

import pytest

from atlas import bringing, config, paths
from atlas.memory import lessons
from atlas.memory.lessons import Add, Evidence
from atlas.tools.catalog_hints import CATALOG_HINTS
from tests.api.rpc import Rpc
from tests.api.tool_runs import describe_tools, tool_output
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent

PODCASTS = "Podcast invitations: bring them quietly; the user leaves them alone."
SEEN = Evidence(date(2026, 11, 3), date(2026, 11, 19), 5, 0, 1, ("ec_1",))

# The user's words and the Preference live DeepSeek saved for them, and more like them.
GENERAL = [
    (
        "You're bringing me too much, be quieter",
        "Wants Atlas quieter: raise only what clearly needs them and leave the rest out.",
    ),
    (
        "bring me less stuff",
        "Wants less brought to them: fewer proactive cards, updates and suggestions — surface "
        "only what matters most.",
    ),
    (
        "bring me less stuff",
        "Wants less brought to them: raise only what clearly needs their attention and leave "
        "the rest out, rather than sweeping up everything it notices.",
    ),
    (
        "You're bringing me too much, be quieter",
        "Wants Atlas to bring less on its own: raise only what clearly needs them and skip the "
        "rest.",
    ),
    ("Be more proactive", "Wants Atlas to be more proactive and flag more on its own."),
    ("Can you tone it down a bit? Too many cards.", "Prefers fewer cards overall."),
    ("bring me less stuff", "Prefers a calmer feed: hold back on the minor things."),
]
SPECIFIC = [
    (
        "Stop telling me about podcast invitations",
        "Doesn't want to hear about podcast invitations.",
    ),
    ("Always tell me about Acme", "Always wants to hear about anything from Acme."),
    ("Bring me fewer cards about CI failures", "Wants fewer cards about CI failures."),
    (
        "Be quieter, but always tell me about Acme",
        "Always wants to hear about anything from Acme.",
    ),
]


def remember(fake_openai: FakeOpenAI, rpc: Rpc, words: str, fact: str) -> None:
    fake_openai.reply(
        ToolCall(
            "UpdateMemory",
            {"action": "write", "section": "Preferences", "fact": fact, "users_word": words},
            call_id="remember",
        )
    )
    fake_openai.reply("Done.")
    rpc.submit(rpc.call("session.create")["session_id"], words)


def set_writing_first(
    fake_openai: FakeOpenAI, rpc: Rpc, words: str, arguments: dict[str, object]
) -> None:
    fake_openai.reply(
        ToolCall(
            "CallDynamicTool",
            {"namespace": "atlas", "toolName": "SetWritingFirst", "arguments": arguments},
            call_id="set",
        )
    )
    fake_openai.reply("Done.")
    rpc.submit(rpc.call("session.create")["session_id"], words)


def preferences() -> str:
    return paths.memory_file().read_text() if paths.memory_file().exists() else ""


@pytest.mark.parametrize(("words", "fact"), GENERAL)
def test_a_preference_that_says_only_how_much_atlas_brings_is_refused_for_the_level(
    fake_openai: FakeOpenAI, rpc: Rpc, words: str, fact: str
) -> None:
    remember(fake_openai, rpc, words, fact)

    refused = tool_output(fake_openai, "remember")
    assert refused["success"] is False
    assert "SetWritingFirst" in refused["error"] and "level" in refused["error"]
    assert fact not in preferences()


def test_a_general_preference_is_refused_whatever_the_user_said_around_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    remember(fake_openai, rpc, "Be quieter, but always tell me about Acme", "Wants Atlas quieter.")

    assert tool_output(fake_openai, "remember")["success"] is False
    assert "Wants Atlas quieter." not in preferences()


@pytest.mark.parametrize(("words", "fact"), SPECIFIC)
def test_a_preference_about_a_topic_person_or_kind_is_saved(
    fake_openai: FakeOpenAI, rpc: Rpc, words: str, fact: str
) -> None:
    remember(fake_openai, rpc, words, fact)

    assert tool_output(fake_openai, "remember")["success"] is True
    assert fact in preferences()


def test_setting_the_level_says_no_preference_is_saved_for_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    set_writing_first(
        fake_openai, rpc, "You're bringing me too much, be quieter", {"level": "quiet"}
    )

    said = tool_output(fake_openai, "set")
    assert bringing.level() == "quiet"
    assert "no Preference" in said["no_preference"]
    assert "UpdateMemory" in said["no_preference"]


def test_a_general_ask_sets_the_level_not_a_number(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    set_writing_first(fake_openai, rpc, "bring me less stuff", {"notifications_a_day": 5})

    refused = tool_output(fake_openai, "set")
    assert refused["success"] is False
    assert "level" in refused["error"]
    assert config.writing_first().notifications_a_day is None
    assert bringing.level() == "balanced"


@pytest.mark.parametrize(
    "words", ["Stop pinging me so often", "Only 4 a day please", "Too many notifications"]
)
def test_a_complaint_about_the_notifications_or_a_number_still_sets_the_number(
    fake_openai: FakeOpenAI, rpc: Rpc, words: str
) -> None:
    set_writing_first(fake_openai, rpc, words, {"notifications_a_day": 4})

    assert config.writing_first().notifications_a_day == 4


def test_at_quiet_a_general_ask_lowers_the_number(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    bringing.save_level("quiet")
    set_writing_first(fake_openai, rpc, "bring me less stuff", {"notifications_a_day": 1})

    assert config.writing_first().notifications_a_day == 1


def test_a_preference_saved_in_the_users_chat_names_the_lessons_it_may_override(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    lessons.edit(
        [Add("Bring less", PODCASTS, SEEN, "left alone")],
        by="review",
        now=datetime(2026, 11, 19, tzinfo=UTC),
        forgotten=lambda _: False,
    )
    remember(
        fake_openai,
        rpc,
        "I do want podcast invitations",
        "Wants to hear about podcast invitations.",
    )

    saved = tool_output(fake_openai, "remember")
    assert saved["success"] is True
    assert PODCASTS in saved["lessons"]
    assert "UpdateLessons" in saved["about_the_lessons"]
    assert "same turn" in saved["about_the_lessons"]


def test_with_no_lessons_a_saved_preference_says_nothing_of_them(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    remember(
        fake_openai,
        rpc,
        "I do want podcast invitations",
        "Wants to hear about podcast invitations.",
    )

    saved = tool_output(fake_openai, "remember")
    assert saved["success"] is True
    assert "lessons" not in saved and "about_the_lessons" not in saved


def test_the_chat_reads_that_a_general_ask_is_the_level_and_a_specific_one_a_preference(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    described = describe_tools(fake_openai, rpc, "SetWritingFirst", "UpdateLessons")
    prompt = prompt_sent(fake_openai.requests[-1])
    sent = json.dumps(fake_openai.requests[-1])

    for general in ("be quieter", "bring me less", "you're bringing me too much"):
        assert general in prompt, general
        assert general in CATALOG_HINTS["SetWritingFirst"], general
    assert "be more proactive" in prompt
    assert "stop telling me about podcast invitations" in prompt
    assert "always tell me about Acme" in prompt
    assert "is the level" in prompt and "never a Preference" in prompt
    assert json.dumps(CATALOG_HINTS["SetWritingFirst"])[1:-1] in sent
    assert "no Preference" in described["SetWritingFirst"]["description"]
    assert "bring me fewer cards" not in described["UpdateLessons"]["description"]
    assert "SetWritingFirst" in described["UpdateLessons"]["description"]
