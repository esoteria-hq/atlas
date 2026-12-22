"""A picture's figures, dates and addresses that its user never gave are found; theirs are not."""

import pytest

from atlas.tools.picture_facts import not_given

FUNNEL = "funnel for last month, for the monday meeting: 480 leads, 120 calls, 36 quotes, 9 signed"


@pytest.mark.parametrize(
    ("shown", "said", "found"),
    [
        (["November: 480 leads, 9 signed"], FUNNEL, ["November: 480 leads, 9 signed"]),
        (["480", "leads", "25% of leads"], FUNNEL, ["25% of leads"]),
        (
            ["Each square 50 × 50 cm", "6 m"],
            "our booth, 6m wide, 3m deep",
            ["Each square 50 × 50 cm"],
        ),
        (["Doors 5.30pm", "6pm"], "party friday 12 june, 6pm", ["Doors 5.30pm"]),
        (
            ["Book at crumbhollow.com"],
            "story for the bakery, Crumb Hollow",
            ["Book at crumbhollow.com"],
        ),
        (["Est. 2014"], "a logo for Copperline", ["Est. 2014"]),
        (["Doors 6.15pm"], "doors at 5:30pm", ["Doors 6.15pm"]),
        (["Call 020 7946 0999"], "call 02079460958", ["Call 020 7946 0999"]),
        (["From $5.30"], "a poster for our cafe", ["From $5.30"]),
        (["12", "35", "customers", "cities"], "a card about our growth", ["12", "35"]),
        (["Tue 16", "Wed 17 Feb"], "closed Mon 15 to Wed 17 Feb", ["Tue 16"]),
    ],
)
def test_what_nobody_gave_is_found(shown: list[str], said: str, found: list[str]) -> None:
    assert not_given(shown, [said]) == found


@pytest.mark.parametrize(
    ("shown", "said"),
    [
        (["Saturday 6 March, 2 to 5pm", "10th birthday"], "our 10th birthday, sat 6 mar, 2 to 5pm"),
        (["1,200 seats", "7:00 pm", "$45.00"], "1200 seats at 7pm for $45"),
        (["2 climbers", "1 estimator"], "were hiring!! two climbers and one estimator"),
        (["First 20 people"], "free buns for the first 20 people"),
        (["1", "2", "3", "Slide it out", "Loosen the roots"], "how to re-pot a plant, pictures"),
        (["Step 1", "Step 2"], "how to change a tyre"),
        (["Day 1", "2", "Day 3", "4"], "kickoff call day 1, data import day 3"),
        (["Q3", "B2B", "V2"], "revenue by quarter"),
        (["You may sit in the sun", "Mark the date"], "a poster for the park"),
        (["The oven is being replaced"], "story for the bakery"),
        (["Doors 5.30pm"], "doors at 5:30pm"),
        (["17:30"], "from 5:30pm"),
        (["17:00 to 19:00"], "from 5pm to 7pm"),
        (["Doors 5:30"], "doors half past five"),
        (["14 March"], "an open day on 14/3"),
        (["14 March 2027"], "an open day, 2027-03-14"),
        (["£20", "50% off"], "twenty pounds, half price"),
        (["250 seats", "25 years"], "two hundred and fifty seats, twenty five years"),
        (["Our 20th year"], "our twentieth year"),
        (["Call 020 7946 0958"], "call 02079460958"),
        (["(555) 014-2233"], "text 555 014 2233"),
        (["Noon, 12:00"], "at noon"),
        ([], "a fox"),
    ],
)
def test_the_users_own_facts_and_plain_words_are_not(shown: list[str], said: str) -> None:
    assert not_given(shown, [said]) == []


def test_something_said_anywhere_in_the_chat_counts() -> None:
    assert (
        not_given(["Saturday 13 June"], ["a party on 12 June", "it's Saturday 13 June now"]) == []
    )


def test_a_listed_fact_stays_listed_until_it_is_gone() -> None:
    said = ["a poster for our dinner", "Take out “Call 555 0142”. Take out “12 March”."]
    listed = ["Call 555 0142", "12 March"]
    assert not_given(["Our dinner", "Call 555 0142"], said, listed=listed) == ["Call 555 0142"]
