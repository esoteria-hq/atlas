"""What a tool step says to the rep (`step_words`): plain words for every registered tool, while it
runs and once it ran, with who or what from its arguments where that's cheap; never the tool's
name."""

import ast
import re
from pathlib import Path
from typing import get_args

import pytest

from atlas.tools.registry import registered_names
from atlas.tools.step_verbs import FORMS, Verb
from atlas.tools.step_words import StepWords, shown_summary, step_words

SNAKE = re.compile(r"[a-z]+_[a-z_]+")


def test_every_tools_words_are_plain_and_begin_a_sentence() -> None:
    names = registered_names()
    assert {"ListCalendarEvents", "SendEmail", "UpdateMemory", "GetDynamicTools"} <= names
    for name in sorted(names):
        words = step_words(name, {})
        assert not SNAKE.search(words.doing + words.did), (name, words)
        assert words.doing[0].isupper() and words.did[0].isupper(), (name, words)


def test_every_verb_a_tool_may_declare_has_both_its_forms() -> None:
    assert set(get_args(Verb.__value__)) == set(FORMS)


def test_a_tool_with_no_words_still_never_shows_its_name() -> None:
    words = step_words("calendar_teleport", {"when": "now"})

    assert "calendar" not in (words.doing + words.did).lower()
    assert words == StepWords(doing="Working on your ask", did="Worked on your ask")


@pytest.mark.parametrize(
    ("tool", "doing", "did"),
    [
        ("FindPartnerCompanies", "Finding matching companies", "Found matching companies"),
        ("ReadPartnerResult", "Reading saved data results", "Read saved data results"),
        ("GetPartnerWorkEmail", "Finding a work email", "Found a work email"),
        (
            "GetPartnerStatus",
            "Checking your data service availability",
            "Checked your data service availability",
        ),
    ],
)
def test_data_operations_explain_their_work(tool: str, doing: str, did: str) -> None:
    assert step_words(tool, {}) == StepWords(doing=doing, did=did)


def test_plain_words_for_a_look_at_the_calendar() -> None:
    assert step_words("ListCalendarEvents", {}) == StepWords(
        doing="Checking your calendar", did="Checked your calendar"
    )


def test_an_email_names_who_it_is_to() -> None:
    email = {"platform": "email", "to": ["Priya Shah <priya@acme.com>"], "body": "Hi"}
    words = step_words("DraftExternalMessage", email)

    assert words.did == "Drafted an email to Priya Shah"
    assert step_words(
        "DraftExternalMessage", {"platform": "email", "to": ["dan@northwind.com"]}
    ).doing == ("Drafting an email to dan@northwind.com")
    assert step_words("DraftExternalMessage", {"platform": "email", "thread_id": "t9"}).did == (
        "Drafted an email"
    )
    assert step_words("SendEmail", {"to": ["dan@northwind.com"]}).did == (
        "Sent an email to dan@northwind.com"
    )
    # A step stored under the old send tool reads as the tool its call goes to now.
    assert step_words("email_send", {"to": ["dan@northwind.com"]}).did == (
        "Drafted an email to dan@northwind.com"
    )
    assert step_words("slack_send", {"channel": "#deals", "send_now": True}).did == (
        "Sent a Slack message to #deals"
    )


def test_a_lookup_says_who_and_a_search_says_what() -> None:
    assert step_words("SearchRolodex", {"words": "Priya Shah"}).did == (
        "Looked up Priya Shah in your Rolodex"
    )
    assert step_words("WebSearch", {"query": "Acme pricing"}).doing == (
        "Searching the web for “Acme pricing”"
    )
    # A search for an app to connect asks the user nothing (ask_to_connect's query).
    assert step_words("AskToConnect", {"query": "notion"}).did == (
        "Searched the apps you can connect for “notion”"
    )
    assert step_words("AskToConnect", {"connector": "notion"}).did == (
        "Asked you to connect an app"
    )


def test_memory_says_what_atlas_remembers() -> None:
    remember = {"action": "write", "section": "Notes", "fact": "Covers the Nordics."}
    assert step_words("UpdateMemory", remember) == StepWords(
        doing="Remembering “Covers the Nordics.” about you",
        did="Remembered “Covers the Nordics.” about you",
    )
    forget = {"action": "forget", "section": "Facts", "fact": "Quota is 1.2M."}
    assert step_words("UpdateMemory", forget).did == "Forgot something"
    assert step_words("RecallMemory", {"query": "quota"}) == StepWords(
        doing="Looking through what Atlas remembers", did="Looked through what Atlas remembers"
    )


def test_a_result_shows_the_rep_only_its_sentences_written_for_them() -> None:
    assert shown_summary("Load exact parameters with read_file.") == ""
    assert shown_summary("Found 2 people in the Rolodex.") == "Found 2 people in the Rolodex."
    assert shown_summary("Wrote to priya_shah@acme.com.") == "Wrote to priya_shah@acme.com."
    assert shown_summary("Saved q3_plan.pdf for you.") == "Saved q3_plan.pdf for you."
    assert shown_summary("The LLM wiki has no pages yet: it fills as Atlas reads.") == ""
    # A tool in Grok Bot's format is the model's word too; a product's name and a noun aren't.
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
    # The repository is no rep.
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


def test_no_words_atlas_writes_ever_reach_a_step_speaking_of_the_rep() -> None:
    # Every string Atlas's tools, connections and integrations could return, as a step shows it.
    seen = 0
    for path in sorted(ATLAS.glob("*/**/*.py")):
        if path.parts[len(ATLAS.parts)] not in WHERE_RESULTS_COME_FROM:
            continue
        for text in _strings(ast.parse(path.read_text())):
            seen += "the rep" in text.lower()
            shown = shown_summary(text)
            assert not re.search(r"(?i)\bthe rep\b", shown), (path, text, shown)
    assert seen > 100


ATLAS = Path(__file__).resolve().parents[2] / "atlas"
WHERE_RESULTS_COME_FROM = {"tools", "connections", "integrations", "approvals", "harness"}


def _strings(tree: ast.AST) -> list[str]:
    """Each string literal, an f-string with its holes as "{…}"."""
    found: list[str] = []
    inside: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            inside.update(id(part) for part in ast.walk(node) if part is not node)
            found.append(
                "".join(str(p.value) if isinstance(p, ast.Constant) else "{…}" for p in node.values)
            )
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in inside
        ):
            found.append(node.value)
    return found


def test_the_notepad_reads_as_atlas_noting_and_rereading_what_it_found() -> None:
    noting = StepWords(doing="Noting what it found", did="Noted what it found")

    assert step_words("WriteFile", {"path": "notepad/acme.md"}) == noting
    assert step_words("EditFile", {"path": "notepad/acme.md"}) == noting
    assert step_words("Read", {"path": "notepad/acme.md"}) == StepWords(
        doing="Reading what it noted", did="Read what it noted"
    )
    assert step_words("SearchFiles", {"pattern": "CFO", "path": "notepad/"}) == StepWords(
        doing="Searching what it noted", did="Searched what it noted"
    )
    assert step_words("WriteFile", {"path": "work/leads.csv"}).did == (
        "Wrote a file on the cloud computer"
    )


def test_the_notepad_never_shows_beside_a_step() -> None:
    assert shown_summary("Made notepad/acme.md (26 bytes).") == ""
    assert shown_summary("The Notepad would hold 50 bytes. Shorten pages.") == "Shorten pages."
