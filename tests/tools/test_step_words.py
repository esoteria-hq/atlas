"""What a tool step says to the user (`step_words`): plain words for every registered tool, never
the tool's name."""

import re

from atlas.tools.registry import registered_names
from atlas.tools.step_words import StepWords, shown_summary, step_words

SNAKE = re.compile(r"[a-z]+_[a-z_]+")


def test_every_tools_words_are_plain_and_begin_a_sentence() -> None:
    names = registered_names()
    assert {"ListCalendarEvents", "SendEmail", "UpdateMemory", "GetDynamicTools"} <= names
    for name in sorted(names):
        words = step_words(name, {})
        assert not SNAKE.search(words.doing + words.did), (name, words)
        assert words.doing[0].isupper() and words.did[0].isupper(), (name, words)


def test_a_tool_with_no_words_still_never_shows_its_name() -> None:
    words = step_words("calendar_teleport", {"when": "now"})

    assert "calendar" not in (words.doing + words.did).lower()
    assert words == StepWords(doing="Working on your ask", did="Worked on your ask")


def test_a_result_shows_the_rep_only_its_sentences_written_for_them() -> None:
    assert shown_summary("Load exact parameters with read_file.") == ""
    assert shown_summary("Found 2 people in People.") == "Found 2 people in People."
    assert shown_summary("Wrote to priya_shah@acme.com.") == "Wrote to priya_shah@acme.com."
    assert shown_summary("Saved q3_plan.pdf for you.") == "Saved q3_plan.pdf for you."
    assert shown_summary("The LLM wiki has no pages yet: it fills as Atlas reads.") == ""
    assert shown_summary("Read it whole with ReadTranscript. Task done.") == "Task done."
    assert shown_summary("Opened it in PowerPoint.") == "Opened it in PowerPoint."
    assert (
        shown_summary(
            "Read the first 15 messages in #deals; there are older ones. To read on, call"
            " ReadSlackConversation again with the same arguments and cursor."
        )
        == "Read the first 15 messages in #deals; there are older ones."
    )


def test_a_step_says_to_the_rep_what_its_result_tells_the_model_about_them() -> None:
    assert shown_summary(
        "No Slack workspace is connected. Ask the rep to connect Slack on the Connectors page."
    ) == ("No Slack workspace is connected. Connect Slack on the Connectors page.")
    assert shown_summary(
        "Proposed: the email to priya@acme.com is waiting for the rep's approval in Atlas. It has"
        " not been sent."
    ) == (
        "Proposed: the email to priya@acme.com is waiting for your approval in Atlas. It has not"
        " been sent."
    )
    assert shown_summary("The rep isn't one of the HubSpot account's owners.") == (
        "You aren't one of the HubSpot account's owners."
    )
    assert shown_summary(
        "Atlas never deletes in the rep's accounts. The rep can do it themselves."
    ) == ("Atlas never deletes in your accounts. You can do it yourself.")
    assert shown_summary(
        "Acme in HubSpot is Dana's record, not the rep's: Atlas changes only the rep's own records."
    ) == ("Acme in HubSpot is Dana's record, not yours: Atlas changes only your own records.")
    assert shown_summary("Superseded by the rep’s correction.") == "Superseded by your correction."
    assert shown_summary("Not shown: the rep hasn't written to them.") == (
        "Not shown: you haven't written to them."
    )
    assert shown_summary("Slack is not one the rep signs in to.") == (
        "Slack is not one you sign in to."
    )
    assert shown_summary("The repository has overlapping paths.") == (
        "The repository has overlapping paths."
    )


def test_a_result_speaking_of_the_user_is_said_to_them_as_one_of_the_rep_is() -> None:
    assert shown_summary("Asked the user; the user's answer carries this work on.") == (
        "Asked you; your answer carries this work on."
    )
    assert shown_summary(
        "No Slack workspace is connected. Ask the user to connect Slack on the Connectors page."
    ) == ("No Slack workspace is connected. Connect Slack on the Connectors page.")
    assert shown_summary(
        "Not run: Email-Finder would spend the user's credits. Nothing was changed. Tell the user"
        " they can ask for it in Atlas's chat."
    ) == ("Not run: Email-Finder would spend your credits. Nothing was changed.")
    assert shown_summary("The users list is empty.") == "The users list is empty."


def test_a_sentence_telling_the_model_to_tell_or_ask_the_rep_is_never_shown() -> None:
    assert shown_summary(
        "Atlas never runs Stripe's refunds. Tell the rep they can do it in Stripe themselves."
    ) == ("Atlas never runs Stripe's refunds.")
    assert shown_summary(
        "The change is still unconfirmed. Inspect Linear and ask the rep before another write."
    ) == ("The change is still unconfirmed.")
    assert (
        shown_summary("Asked the rep; their answer comes as their next message, so stop here.")
        == ""
    )
    assert (
        shown_summary("The page is held for the rep; your browser carries on in a fresh tab.") == ""
    )


def test_the_notepad_never_shows_beside_a_step() -> None:
    assert shown_summary("Made notepad/acme.md (26 bytes).") == ""
    assert shown_summary("The Notepad would hold 50 bytes. Shorten pages.") == "Shorten pages."
