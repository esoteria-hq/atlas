"""A card's yes word in its forms, as its countdown, pill and settled line say it: under way, gone
through and not."""

import pytest

from atlas.api.yes_forms import not_through, under_way, went_through
from atlas.approvals.lesson_offers import YES as OFFER_YES


@pytest.mark.no_database
@pytest.mark.parametrize(
    ("yes", "doing", "went", "not_went"),
    [
        ("Book", "Booking", "Booked", "Didn't book"),
        ("Send", "Sending", "Sent", "Didn't send"),
        ("Update", "Updating", "Updated", "Didn't update"),
        ("Maybe", "Saying maybe", "Said maybe", "Didn't maybe"),
        ("Cancel meeting", "Cancelling meeting", "Cancelled meeting", "Didn't cancel meeting"),
        ("Spend credits", "Spending credits", "Spent credits", "Didn't spend credits"),
        ("Add to note", "Adding to note", "Added to note", "Didn't add to note"),
        ("Pay and start", "Paying", "Paid", "Didn't pay"),
        ("Reply", "Replying", "Replied", "Didn't reply"),
        ("Continue", "Continuing", "Continued", "Didn't continue"),
        ("Run", "Running", "Ran", "Didn't run"),
        ("Submit", "Submitting", "Submitted", "Didn't submit"),
    ],
)
def test_each_yes_reads_in_its_three_forms(yes: str, doing: str, went: str, not_went: str) -> None:
    assert (under_way(yes), went_through(yes), not_through(yes)) == (doing, went, not_went)


@pytest.mark.no_database
def test_each_lessons_offer_says_after_its_yes_only_what_it_did() -> None:
    assert {kind: went_through(yes) for kind, yes in OFFER_YES.items()} == {
        "stop_bringing": "Stopped bringing",
        "send_without_asking": "Allowed without asking",
        "still_want": "Removed it",
        "set_eager": "Set to Eager",
    }
