"""Which yes question lifts which stop question, and how sure it must be
(`api.ambient_decision.LIFTED_BY`)."""

import pytest

from atlas.api import ambient_decision
from atlas.integrations.typesafe import Answers

ITEM = {"which_item": "item-1"}
NO_ITEM = {"which_item": "none"}


@pytest.mark.parametrize(
    ("scores", "picked", "wakes"),
    [
        ({"problem": 0.87, "open_item": 0.55, "automated": 0.9}, ITEM, False),
        ({"problem": 0.87, "automated": 0.9, "asked_to_watch": 0.6}, {}, True),
        ({"open_item": 0.6, "automated": 0.9, "nothing_new": 0.75, "ends_item": 0.8}, ITEM, True),
        ({"open_item": 0.6, "nothing_new": 0.75}, ITEM, False),
        ({"ends_item": 0.8, "users_rule": 0.9}, ITEM, False),
        ({"open_item": 0.5, "nothing_to_act_on": 0.9}, ITEM, True),
        ({"ask_or_promise": 0.8, "automated": 0.2}, {}, True),
        (
            {
                "open_item": 0.61,
                "asked_to_watch": 0.06,
                "automated": 0.9,
                "nothing_to_act_on": 0.84,
            },
            ITEM,
            False,
        ),
        ({"buyer": 0.9, "automated": 0.95}, {}, True),
        ({"money": 0.9, "problem": 0.8, "automated": 0.95}, {}, True),
        ({"problem": 0.87, "money": 0.55, "buyer": 0.45, "automated": 0.95}, {}, False),
        ({"buyer": 0.98, "automated": 0.99, "nothing_to_act_on": 0.8}, {}, True),
        ({"buyer": 0.98, "nothing_to_act_on": 0.8}, {}, True),
        ({"buyer": 0.6, "nothing_to_act_on": 0.8}, {}, False),
        ({"money": 0.95, "automated": 0.95, "nothing_to_act_on": 0.9}, {}, False),
        (
            {"asked_to_watch": 0.62, "money": 0.89, "automated": 0.8, "nothing_to_act_on": 0.8},
            {},
            True,
        ),
        (
            {
                "open_item": 0.69,
                "asked_to_watch": 0.45,
                "automated": 1.0,
                "nothing_to_act_on": 0.82,
            },
            ITEM,
            False,
        ),
        ({"ask_or_promise": 0.73, "ends_item": 0.42, "nothing_new": 0.94}, {}, False),
        ({"ask_or_promise": 0.73, "ends_item": 0.42, "nothing_new": 0.94}, NO_ITEM, False),
        ({"ask_or_promise": 0.73, "ends_item": 0.42, "nothing_new": 0.94}, ITEM, True),
        ({"open_item": 0.6, "nothing_to_act_on": 0.9}, NO_ITEM, False),
        ({"open_item": 0.6}, {}, False),
        ({"buyer": 0.87, "money": 0.87, "automated": 0.73, "automatic_reply": 0.94}, {}, False),
        (
            {"buyer": 0.84, "problem": 0.88, "automated": 0.77, "automatic_reply": 0.94},
            {},
            True,
        ),
        (
            {"buyer": 0.93, "ends_item": 0.64, "problem": 0.53, "automatic_reply": 0.04},
            ITEM,
            True,
        ),
        (
            {"buyer": 0.92, "ask_or_promise": 0.74, "problem": 0.52, "automatic_reply": 0.12},
            ITEM,
            True,
        ),
        ({"money": 0.87, "problem": 0.76, "ask_or_promise": 0.72, "scam": 0.85}, {}, False),
        ({"money": 0.87, "problem": 0.76, "scam": 0.85, "asked_to_watch": 0.8}, {}, True),
        (
            {
                "open_item": 0.96,
                "ask_or_promise": 0.99,
                "date": 0.81,
                "money": 0.99,
                "problem": 0.99,
                "automated": 0.99,
                "nothing_to_act_on": 0.01,
                "nothing_new": 0.94,
            },
            ITEM,
            True,
        ),
        ({"open_item": 0.6, "problem": 0.55, "nothing_new": 0.94}, ITEM, False),
    ],
)
def test_which_yes_lifts_which_stop(
    scores: dict[str, float], picked: dict[str, str], wakes: bool
) -> None:
    from atlas import config

    answers = Answers(scores, picked, "jev")
    assert ambient_decision.woke(answers, config.decision_model()) is wakes
