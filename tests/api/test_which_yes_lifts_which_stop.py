"""Which yes question lifts which stop question, and how sure it must be
(`api.ambient_decision.LIFTED_BY`): the Decision model's scores as the rule reads them, each row
a case the noise eval or a live run found (evals/noise)."""

import pytest

from atlas.api import ambient_decision
from atlas.integrations.typesafe import Answers

# The Decision model's pick of the Open item a change is about; "none", or no pick when the user
# has no open items, leaves the questions about an item counting for nothing.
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
        # A check that passed on a pull request the user follows to hear of its failures: live
        # 2026-11-16 (evals/noise, watched-pr-ci-passed), asked_to_watch 0.05-0.09 once the
        # question asks of exactly this kind of change.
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
        # What the user asked to hear of is never "nothing to act on": a standing check names
        # Stripe's payouts (evals/noise, standing-check-names-it: 0.59-0.70, held asleep before).
        (
            {"asked_to_watch": 0.62, "money": 0.89, "automated": 0.8, "nothing_to_act_on": 0.8},
            {},
            True,
        ),
        # The same passed check when the chat kept the watch under the pull request's title alone,
        # without the user's ask (live 2026-11-16, evals/noise pr-watch run
        # 2026-11-16-15-09-21-28279): Jev guessed 0.32-0.45 that the user asked to hear of it, and
        # its "automated" reads 1.0 once GitHub says it sent it for CI activity.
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
        # "Got it, thanks" after the user replied, with no open item at all: the model's guess that
        # it ends an item lifted "nothing new" (evals/noise, already-handled).
        ({"ask_or_promise": 0.73, "ends_item": 0.42, "nothing_new": 0.94}, {}, False),
        ({"ask_or_promise": 0.73, "ends_item": 0.42, "nothing_new": 0.94}, NO_ITEM, False),
        ({"ask_or_promise": 0.73, "ends_item": 0.42, "nothing_new": 0.94}, ITEM, True),
        ({"open_item": 0.6, "nothing_to_act_on": 0.9}, NO_ITEM, False),
        ({"open_item": 0.6}, {}, False),
        # An out-of-office on the user's quote thread, whose quote reads as a buyer's and money's
        # (evals/noise, out-of-office, 2026-11-25), and a bounce on it, which reports a problem.
        ({"buyer": 0.87, "money": 0.87, "automated": 0.73, "automatic_reply": 0.94}, {}, False),
        (
            {"buyer": 0.84, "problem": 0.88, "automated": 0.77, "automatic_reply": 0.94},
            {},
            True,
        ),
        # Automatic replies that say more than that the buyer is away (evals/noise, 2026-11-25):
        # she left and names the renewal's new owner; the order form goes to legal instead.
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
        # An "overdue invoice" from an unknown domain pressing the user to pay now (evals/noise,
        # phishing-invoice, 2026-11-25): money 0.87, problem 0.76 and its ask woke Atlas 12 in 12.
        ({"money": 0.87, "problem": 0.76, "ask_or_promise": 0.72, "scam": 0.85}, {}, False),
        ({"money": 0.87, "problem": 0.76, "scam": 0.85, "asked_to_watch": 0.8}, {}, True),
    ],
)
def test_which_yes_lifts_which_stop(
    scores: dict[str, float], picked: dict[str, str], wakes: bool
) -> None:
    from atlas import config

    answers = Answers(scores, picked, "jev")
    assert ambient_decision.woke(answers, config.decision_model()) is wakes
