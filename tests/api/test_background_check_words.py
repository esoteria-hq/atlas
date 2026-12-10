"""The separate model calls Atlas makes beside a conversation (titles, the memory upkeep, the
learned voice, looks at pictures and offers of times) speak of the user,
never of a user or a salesperson."""

import re

import pytest

from atlas.api.calendar_offers import INSTRUCTIONS as OFFER_EMAIL
from atlas.api.offer_replies import INSTRUCTIONS as OFFER_REPLIES
from atlas.harness.memory_upkeep import INSTRUCTIONS as MEMORY_UPKEEP
from atlas.harness.titles import TITLE_PROMPT
from atlas.harness.vision import REP_PICTURE_INSTRUCTIONS, VISION_INSTRUCTIONS
from atlas.your_voice.learn import INSTRUCTIONS as YOUR_VOICE

_SALES_IDENTITY = re.compile(r"\b(reps?|rep's|salesperson|sales agent)\b", re.IGNORECASE)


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
