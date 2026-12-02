"""The three brief skills in Grok Bot's skill style (.scratch/atlas-harness-v2/issues/26): each
reads the Rolodex first and checks newer sources before trusting a page, the write-up's follow-up
is drafted to a card, and every tool a skill names is either one its brief run has (a routine
run's tools, docs/adr/2026-11-04-built-in-briefs-get-a-routines-tools.md) or one only the user's
chat uses, with the user there."""

import re

from atlas.api.brief_execution import SKILLS
from atlas.skills.catalog import load
from atlas.tools.registry import registered_names
from atlas.tools.toolsets import GET_DYNAMIC_TOOLS, NEEDS_THE_USER_THERE, SAVES_SKILLS, TOOLSETS

# What a brief run reaches besides its toolset: the tools it looks up and calls by name.
LOOKED_UP = {GET_DYNAMIC_TOOLS}
_PASCAL = re.compile(r"\b[A-Z][a-z]+(?:[A-Z][a-z]*)+\b")


def test_each_brief_skill_reads_the_rolodex_first_and_trusts_newer_sources_over_a_page() -> None:
    for name in SKILLS.values():
        text = load(name)["content"]
        assert "SearchRolodex" in text and "ReadRolodexFile" in text, name
        assert "go with the newer source" in text, name
        # A lasting change is the user's own version of the skill, never a brief note.
        assert "is the user's own version of this skill" in text, name
        assert "brief note" not in text, name


def test_a_brief_skill_names_only_its_runs_tools_and_chats() -> None:
    tools = registered_names()
    available = set(TOOLSETS["brief"]) | LOOKED_UP | NEEDS_THE_USER_THERE | SAVES_SKILLS
    for name in SKILLS.values():
        named = set(_PASCAL.findall(load(name)["content"])) & tools
        assert named <= available, name


def test_the_write_up_drafts_its_follow_up_to_a_card_and_never_sends_from_its_run() -> None:
    text = load("meeting-write-up")["content"]

    assert "with DraftExternalMessage: it comes back to the user as a card" in text
    assert "A write-up run sends nothing, and the only record it changes is the deal" in text
    assert "also draft it with DraftExternalMessage" in text
    assert "a rewrite of a write-up drafts nothing new" in text
    assert "End with a **Next Steps** section" in text


def test_the_write_up_updates_one_deal_and_changes_nothing_when_none_or_several_fit() -> None:
    text = load("meeting-write-up")["content"]

    assert "## Updating the deal" in text
    assert "With more than one, update one only when the call itself names it" in text
    assert "When the call names none of them, or there is no open deal, change nothing" in text
    assert "is not proposed again: say under **CRM** that it waits on their card" in text
    assert "`close_date`: only when the customer stated a timeline on the call" in text
    assert "UpdateBriefNotes with action `set_crm`" in text


def test_the_morning_brief_lists_meetings_agreed_in_writing_with_no_invite() -> None:
    text = load("morning-brief")["content"]

    assert "never reached the calendar" in text
    assert "**Not on your calendar yet**" in text


def test_a_meeting_brief_gives_the_ask_word_for_word_and_the_likely_pushback() -> None:
    text = load("meeting-brief")["content"]

    assert "**The ask:**" in text and "word for word" in text
    assert "**Likely pushback:**" in text


def test_the_brief_skills_end_on_what_they_couldnt_check_and_leave_out_what_isnt_connected() -> (
    None
):
    # As Grok Bot's research report ends (V41): each failed read and why, or none.
    for name in ("morning-brief", "meeting-brief"):
        text = load(name)["content"]
        assert "**Couldn't check:**" in text, name
        assert "**Coverage:**" not in text, name
        assert "A source that isn't connected, can't be read or has nothing is a gap" not in text, (
            name
        )
        assert "never list a source you chose not to read" in text, name
