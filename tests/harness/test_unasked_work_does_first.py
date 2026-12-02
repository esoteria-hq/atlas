"""Work nobody asked for (a Wake-up, an Open item's check) does what it is allowed to and then
shows it: it reads its own Autonomy and routines rule, never the chat's "offer and wait for a
yes", and asks only for what only the user has. The chat and a routine's run, which someone asked
for, keep the chat's."""

import pytest

from atlas.harness.task_authority import STANDING_PURPOSE
from atlas.store.run_kind import KINDS
from atlas.tools import registry
from tests.harness.test_background_run_prompt import run_prompt
from tests.harness.test_prompt import prompt, v2_section

AUTONOMY = "## Autonomy"
ROUTINES = "## Routines and briefs"
OWN_WORK = "## Work Atlas starts on its own"
NOBODY_ASKED = ["wake_up", "open_item_check"]


def test_only_a_wake_up_and_an_open_item_check_are_work_nobody_asked_for() -> None:
    assert sorted(kind.name for kind in KINDS if kind.nobody_asked) == sorted(NOBODY_ASKED)


@pytest.mark.parametrize("run", NOBODY_ASKED)
def test_work_nobody_asked_for_never_offers_and_waits(run: str) -> None:
    autonomy = v2_section(prompt(run), AUTONOMY)

    assert "wait for a yes" not in autonomy and "Never start it on your own" not in autonomy
    assert "inside what the user asked for" not in autonomy
    assert "Nobody asked for this work" in autonomy
    assert "Never ask whether to look into, prepare or take up something" in autonomy


@pytest.mark.parametrize("run", NOBODY_ASKED)
def test_work_nobody_asked_for_asks_only_for_what_only_the_user_has(run: str) -> None:
    autonomy = v2_section(prompt(run), AUTONOMY)

    assert "only for what only they have" in autonomy
    assert "Finish everything that doesn't depend on it first" in autonomy
    assert "once" in autonomy
    assert "widen your access or get around a safety check" in autonomy


@pytest.mark.parametrize("run", NOBODY_ASKED)
def test_work_nobody_asked_for_never_offers_a_routine(run: str) -> None:
    routines = v2_section(prompt(run), ROUTINES)

    assert "offer one in a sentence" not in routines
    assert "Offer or create one" not in routines and "Err toward proposing" not in routines
    assert "never offer one" in routines


@pytest.mark.parametrize("run", NOBODY_ASKED)
def test_its_allowed_changes_run_and_are_reported(run: str) -> None:
    own = v2_section(prompt(run), OWN_WORK)

    assert "also goes on a card" not in own
    assert "the user's settings and Auto Review decide whether it runs now" in own
    assert "the card is the question, so it doesn't ask whether to prepare it" in own


def test_the_task_notes_standing_purpose_says_the_same_of_its_changes() -> None:
    assert "also goes on a card" not in STANDING_PURPOSE
    assert "the user's settings and Auto Review decide whether it runs now" in STANDING_PURPOSE


def test_the_chat_still_offers_a_next_step_and_waits() -> None:
    text = prompt("chat")

    assert "offer it in one sentence and wait for a yes. Never start it on your own" in text
    assert "offer one in a sentence rather than skipping it" in text
    assert "Nobody asked for this work" not in text


def test_a_routines_run_keeps_the_chats_autonomy() -> None:
    autonomy = v2_section(run_prompt("routineRun"), AUTONOMY)

    assert "inside what the user asked for" in autonomy
    assert "Nobody asked for this work" not in autonomy


def test_a_card_carries_the_work_never_an_offer_to_do_it() -> None:
    tools = {tool["name"]: tool for tool in registry.definitions("proactive")}
    description = str(tools["PublishResultCard"]["description"])

    assert (
        'or offering to do work you could do now ("shall I")? Then go back and do it' in description
    )
    assert "the user may take or leave, never an offer to do it" in description
    assert "that you can't do for them" in description
    assert "true for something the user may take or leave, with" not in description
