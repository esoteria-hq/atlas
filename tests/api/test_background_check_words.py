"""The separate model calls Atlas makes beside a conversation (titles, the memory upkeep, the
learned voice, looks at pictures, offers of times and the paid sales
service) speak of the user, never of a rep or a salesperson."""

import re

import pytest

from atlas.api.calendar_offers import INSTRUCTIONS as OFFER_EMAIL
from atlas.api.offer_replies import INSTRUCTIONS as OFFER_REPLIES
from atlas.harness.memory_upkeep import INSTRUCTIONS as MEMORY_UPKEEP
from atlas.harness.titles import TITLE_PROMPT
from atlas.harness.vision import REP_PICTURE_INSTRUCTIONS, VISION_INSTRUCTIONS
from atlas.integrations.blitz import KEY_NAME
from atlas.tools.registry import definitions
from atlas.your_voice.learn import INSTRUCTIONS as YOUR_VOICE
from tests.api.sales_quotes import price_list

_SALES_IDENTITY = re.compile(r"\b(reps?|rep's|salesperson|sales agent)\b", re.IGNORECASE)


def _sales_quote_words(monkeypatch: pytest.MonkeyPatch) -> str:
    """The ProposeSalesQuote tool as a chat run is offered it, where Atlas's own lookups are on."""
    monkeypatch.setenv(KEY_NAME, "blitz-key")
    price_list()
    [tool] = [tool for tool in definitions("chat") if tool["name"] == "ProposeSalesQuote"]
    # The card heading every card-making tool takes is the registry's words, not this tool's.
    own = {k: v for k, v in tool["parameters"]["properties"].items() if k != "heading"}
    return str([tool["description"], own])


@pytest.mark.parametrize(
    "words",
    [
        TITLE_PROMPT,
        MEMORY_UPKEEP,
        YOUR_VOICE,
        VISION_INSTRUCTIONS,
        REP_PICTURE_INSTRUCTIONS,
        OFFER_EMAIL,
        OFFER_REPLIES,
    ],
    ids=[
        "title",
        "memory upkeep",
        "your voice",
        "web page",
        "users picture",
        "offer email",
        "offer replies",
    ],
)
def test_a_side_calls_instructions_speak_of_the_user(words: str) -> None:
    assert _SALES_IDENTITY.search(words) is None


def test_the_sales_quote_tool_speaks_of_the_user(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _SALES_IDENTITY.search(_sales_quote_words(monkeypatch)) is None


def test_the_sales_quote_tool_opens_with_when_to_offer_and_leaves_authority_to_the_core(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    words = _sales_quote_words(monkeypatch)

    assert words.startswith(
        "[\"Offer Atlas's paid service for the steps the user named no tool of theirs for"
    )
    # What an accepted quote permits is said once, in the main instructions.
    assert "a data quote the user accepted authorizes" not in words
