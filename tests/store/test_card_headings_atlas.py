"""A heading starting with Atlas stays when it names a product or project, and is refused when
Atlas is the agent subject or meta-machinery."""

import pytest

from atlas.store.card_headings import checked

CHAT = "Priya: the pilot is $30,000 for the year. Globex renewal is 12.5k. Seats: 25."


@pytest.mark.parametrize(
    "written",
    [
        "Atlas 0.1.18 is live ahead of the beta teaser",
        "Atlas PR #474 merged; #472 is still open",
        "Atlas live voice: a test for visual interruptions",
        "Atlas private-beta video: check the seat claim",
        "Atlas Home offers an older version than it lists",
        "Atlas for Mac's Google review was reported submitted",
        "Atlas's Ohio server triggered a monitoring alarm",
        "Atlas check-in moved to 3pm",
        "Atlas, Inc. signed the annual renewal",
        "Atlas reviews on G2 hit 4.9 stars",
        "Atlas flags for voice mode are ready",
    ],
)
def test_a_heading_about_a_product_named_atlas_is_kept(written: str) -> None:
    assert checked(written, CHAT) == written
