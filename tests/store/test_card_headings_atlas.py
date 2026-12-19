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


@pytest.mark.parametrize(
    "written",
    [
        "Atlas",
        "Atlas:",
        "Atlas: reply to Priya",
        "Atlas noticed a new reply from Priya",
        "Atlas checked your inbox",
        "Atlas found three new prospects",
        "Atlas prepared the pilot brief",
        "Atlas drafted a reply to Priya",
        "Atlas flagged a renewal risk",
        "Atlas reviewed the security questionnaire",
        "Atlas updated the deal stage",
        "Atlas sent the follow-up",
        "Atlas saved the contract",
        "Atlas created a draft",
        "Atlas recommended calling Priya",
        "Atlas recommends calling Priya",
        "Atlas suggests moving the call",
        "Atlas wants your input on pricing",
        "Atlas needs HubSpot connected",
        "Atlas stopped watching the thread",
        "Atlas couldn't reach HubSpot",
        "Atlas couldn’t reach HubSpot",
        "Atlas can't read your calendar",
        "Atlas won't send without your OK",
        "Atlas didn't find new mail",
        "Atlas doesn't have Slack access",
        "Atlas is waiting on your answer",
        "Atlas has a draft ready",
        "Atlas will follow up Monday",
        "Atlas would need Gmail access",
        "Atlas should check again Friday",
        "Atlas already sent the reply",
        "Atlas'll check again Friday",
        "Atlas'd need Gmail access",
        "Atlas reminder about Priya",
        "Atlas alert on Globex",
        "Atlas update on Globex",
        "Atlas summary for Monday",
        "Atlas report on pipeline",
        "Atlas check on Acme",
        "Atlas brief for your 2pm",
        "Atlas run hit a snag",
        "Atlas task for Acme",
        "Atlas round finished",
        "Atlas wake-up on Slack",
        "Atlas notification for Acme",
        "Atlas's check on Acme",
        "Atlas’s summary of the call",
        "Atlas's report on renewals",
        "Atlas's run hit a snag",
        "Atlas's round finished",
        "Atlas's alert on billing",
        "Atlas's update on Globex",
        "Atlas's reminder for Friday",
        "Atlas's note on Priya",
        "Atlas's waiting on your answer",
        "atlas noticed a reply",
    ],
)
def test_a_self_referential_atlas_heading_is_refused(written: str) -> None:
    assert checked(written, CHAT) is None
