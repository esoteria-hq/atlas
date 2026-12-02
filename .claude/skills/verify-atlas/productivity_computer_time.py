"""The cloud computer time scenarios of `productivity-engine.py` (features/chat.md, Computer time
while a turn holds): the month's hours used, and a chat's last answer held so they run out in the
turn it ends. `SCENARIOS` joins the engine fixture's scenarios by name; each takes its `Fixture`."""

from typing import Protocol

import card_tour  # beside this file, on the path as the script's own folder
import fixture_computer  # beside this file, on the script's path

from tests.fakes.fake_openai import FakeOpenAI, Hold

# The ask whose only answer `hold-answer` holds: a turn with no next one.
LAST_ANSWER_ASK = "When does Acme renew?"


class ComputerTime(Protocol):
    """What these scenarios use of the engine fixture."""

    model: FakeOpenAI
    cloud: fixture_computer.CloudFixture | None
    answer_hold: Hold | None


def _computer_hours_used(fixture: ComputerTime) -> dict[str, object]:
    """The broker has the month's hours used, as the server's does past them."""
    if fixture.cloud is None:
        raise ValueError("The fixture's cloud computer hasn't started.")
    return fixture.cloud.broker.use_the_months_hours()


def _hold_answer(fixture: ComputerTime) -> dict[str, object]:
    """The chat asking `LAST_ANSWER_ASK` holds its model call, whose answer ends the turn."""
    fixture.answer_hold = Hold()
    fixture.model.reply(
        fixture.answer_hold,
        card_tour.say("Acme renews on 30 November.", end_turn=True),
        when=card_tour.holding(LAST_ANSWER_ASK),
    )
    return {"holding": f"the answer to {LAST_ANSWER_ASK!r}"}


def _release_answer(fixture: ComputerTime) -> dict[str, object]:
    if fixture.answer_hold is None:
        raise ValueError("No answer is held.")
    fixture.answer_hold.release()
    fixture.answer_hold = None
    return {"released": "the held answer"}


SCENARIOS = {
    # The cloud computer out of the month's hours, to pause the work using it.
    "computer-hours-used": _computer_hours_used,
    # A chat's only answer held, to run the hours out in the turn it ends.
    "hold-answer": _hold_answer,
    "release-answer": _release_answer,
}
