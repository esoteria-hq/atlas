"""A chat draft decided during its turn's last model call, a scenario of `productivity-engine.py`
(features/chat.md, A Send during the turn's last call): the chat asking `DRAFT_ASK` drafts an
email to Sam, then holds the model call that ends its turn until `release-draft-turn`, so the
user can press Send while that turn still goes. The decision then wakes Atlas, which says it
went. `SCENARIOS` joins the engine fixture's scenarios by name; each takes its `Fixture`."""

from typing import Protocol

import card_tour  # beside this file, on the path as the script's own folder

from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall

DRAFT_ASK = "Email Sam that the Globex pilot starts Monday"


class LastCall(Protocol):
    """What these scenarios use of the engine fixture."""

    model: FakeOpenAI
    # The user's Google address the fixture signs in.
    address: str
    last_call_hold: Hold | None


def _hold_draft_turn(fixture: LastCall) -> dict[str, object]:
    """The chat asking `DRAFT_ASK`: a draft to Sam, then its last call held, then the wake's
    reply once the Send went."""
    asking = card_tour.holding(DRAFT_ASK)
    fixture.last_call_hold = Hold()
    fixture.model.reply(
        card_tour.say("Here's the email to Sam."),
        ToolCall(
            "DraftExternalMessage",
            {
                "platform": "email",
                "account": fixture.address,
                "to": ["sam@globex.com"],
                "subject": "Globex pilot starts Monday",
                "body": "Hi Sam,\n\nThe Globex pilot starts Monday.\n\nDana",
            },
        ),
        when=asking,
    )
    fixture.model.reply(
        fixture.last_call_hold,
        card_tour.say("It waits for your Send.", end_turn=True),
        when=asking,
    )
    fixture.model.reply(
        card_tour.say("Sent: Sam knows it starts Monday.", end_turn=True), when=asking
    )
    return {"holding": f"the last call of the chat asking {DRAFT_ASK!r}"}


def _release_draft_turn(fixture: LastCall) -> dict[str, object]:
    if fixture.last_call_hold is None:
        raise ValueError("No draft turn is held.")
    fixture.last_call_hold.release()
    fixture.last_call_hold = None
    return {"released": "the draft turn's last call"}


SCENARIOS = {
    "hold-draft-turn": _hold_draft_turn,
    "release-draft-turn": _release_draft_turn,
}
