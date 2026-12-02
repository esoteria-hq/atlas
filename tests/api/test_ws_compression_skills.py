"""A summary names the skills the chat loaded, so Atlas knows to reload them after compression."""

from tests.api.rpc import Json, Rpc
from tests.api.test_ws_compression import LONG_BRIEF, PAST_THE_THRESHOLD, SUMMARY, long_session
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.side_calls import is_compression_call

LOADED_TWO = (
    "Skills you loaded: prospecting, meeting-brief. Reload one with Skill before relying on it."
)


def _summary_sent(fake_openai: FakeOpenAI) -> str:
    """The summary as the newest model request carries it: its first message."""
    first: Json = conversation(fake_openai.requests[-1])[0]
    assert first["content"].startswith("[EARLIER CONVERSATION, SUMMARISED]")
    return str(first["content"])


def _session_that_loaded_two_skills(fake_openai: FakeOpenAI, rpc: Rpc) -> str:
    """A session whose first run loaded `prospecting` (twice, once for a reference file) and
    `meeting-brief`, failed to load a skill that doesn't exist, then wrote a long brief; the next
    run carried 250K input tokens."""
    reference = {"name": "prospecting", "file_path": "references/result-quality.md"}
    fake_openai.reply(ToolCall("Skill", {"name": "prospecting"}))
    fake_openai.reply(ToolCall("Skill", {"name": "no-such-skill"}))
    fake_openai.reply(ToolCall("Skill", {"name": "meeting-brief"}))
    fake_openai.reply(ToolCall("Skill", reference))
    fake_openai.reply(LONG_BRIEF)
    fake_openai.reply("Noted.", usage=PAST_THE_THRESHOLD)
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Prep me for the Acme meeting")
    rpc.submit(session_id, "I cover the Nordics")
    return session_id


def test_a_summary_ends_by_naming_each_skill_the_chat_loaded_once_in_load_order(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = _session_that_loaded_two_skills(fake_openai, rpc)
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")

    rpc.submit(session_id, "And Globex?")

    summary = _summary_sent(fake_openai)
    assert f"{LOADED_TWO}\n\n--- END OF SUMMARY ---" in summary
    assert summary.count("Skills you loaded") == 1


def test_a_chat_that_loaded_no_skill_has_no_skills_line_in_its_summary(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = long_session(fake_openai, rpc)
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")

    rpc.submit(session_id, "And Globex?")

    assert "Skills you loaded" not in _summary_sent(fake_openai)


def test_a_second_summary_keeps_the_skills_the_first_one_named_and_adds_new_loads(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = _session_that_loaded_two_skills(fake_openai, rpc)
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")
    rpc.submit(session_id, "And Globex?")
    fake_openai.reply(ToolCall("Skill", {"name": "seller-context"}))
    fake_openai.reply(ToolCall("Skill", {"name": "meeting-brief"}))
    fake_openai.reply(LONG_BRIEF.replace("Acme", "Initech"), usage=PAST_THE_THRESHOLD)
    rpc.submit(session_id, "How is Initech doing?")
    # The summarizer copies the first summary's line; the summary still names each skill once.
    fake_openai.reply(f"Both renew in March.\n{LOADED_TWO}", when=is_compression_call)
    fake_openai.reply("Umbrella is new.")

    rpc.submit(session_id, "And Umbrella?")

    summary = _summary_sent(fake_openai)
    assert "Both renew in March." in summary
    assert summary.count("Skills you loaded") == 1
    assert (
        "Skills you loaded: prospecting, meeting-brief, seller-context. "
        "Reload one with Skill before relying on it.\n\n--- END OF SUMMARY ---"
    ) in summary
