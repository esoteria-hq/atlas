"""A chat's send an engine restart cuts off, then found in Sent at start, a scenario of
`productivity-engine.py` (features/chat.md, A send found after a restart). The chat asking
`ASK` drafts an email to Nina; `hold-landed-send` lets the next send land in the fake Gmail's
Sent and holds its answer, so the card can't tell whether it went. As the send lands, the fake
Google's sign-ins and mailboxes are saved beside the profile (`SAVED` in the run's folder), with
the wake's reply still owed; `restore` puts them back when the fixture starts again after
`restart engine`, so the start-up look meets the same Gmail and the woken turn has its reply.
`SCENARIOS` joins the engine fixture's scenarios by name; each takes its `Fixture`."""

import pickle
from pathlib import Path
from typing import Protocol

import card_tour  # beside this file, on the path as the script's own folder
import httpx

from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall

ASK = "Email Nina that the Fabrikam pilot starts Monday"
# The wake's words once Atlas found the send in Sent.
WOKEN = "Sent: Nina knows it starts Monday."
# What the fixture keeps across a restart, in the run's folder beside `home`.
SAVED = "fixture-google.pickle"


class LandingGoogle(FakeGoogle):
    """The fixture's fake Google: with `answer_hold` set, a Gmail send lands in Sent and then
    its answer waits there, as one an engine stop cuts off after Gmail took it."""

    def __init__(self, clock: MovableClock | None = None) -> None:
        super().__init__(clock)
        self.answer_hold: Hold | None = None

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        answer = await super().handle_async_request(request)
        sent = request.method == "POST" and request.url.path.endswith("/messages/send")
        if sent and answer.status_code == 200 and self.answer_hold is not None:
            await self.answer_hold.reach()
        return answer


class AcrossRestart(Protocol):
    """What these scenarios use of the engine fixture."""

    model: FakeOpenAI
    google: LandingGoogle
    # The user's Google address the fixture signs in.
    address: str
    # The run's folder, which holds the profile (`home`).
    run_folder: Path


class _SavingHold(Hold):
    """The landed send's answer waits here, the fake Google saved first."""

    def __init__(self, google: FakeGoogle, path: Path) -> None:
        super().__init__()
        self._google = google
        self._path = path

    async def reach(self, *, session: str | None = None) -> None:
        save(self._google, self._path)
        await super().reach(session=session)


def save(google: FakeGoogle, path: Path) -> None:
    """The fake Google's sign-ins and mailboxes, which a restarted fixture would forget."""
    kept = {
        "tokens": google._tokens,
        "refresh_tokens": google._refresh_tokens,
        "mailboxes": google._mailboxes,
    }
    path.write_bytes(pickle.dumps(kept))


def restore(google: FakeGoogle, model: FakeOpenAI, folder: Path) -> bool:
    """At the fixture's start: what `save` kept, put back, and the wake's reply queued again.
    False when nothing was kept (a run's first start)."""
    path = folder / SAVED
    if not path.exists():
        return False
    kept = pickle.loads(path.read_bytes())
    google._tokens.update(kept["tokens"])
    google._refresh_tokens.update(kept["refresh_tokens"])
    google._mailboxes.update(kept["mailboxes"])
    model.reply(card_tour.say(WOKEN, end_turn=True), when=card_tour.holding(ASK))
    return True


def _email_nina(fixture: AcrossRestart) -> dict[str, object]:
    """The chat asking `ASK`: a draft to Nina, then the turn ends waiting on its Send."""
    asking = card_tour.holding(ASK)
    fixture.model.reply(
        card_tour.say("Here's the email to Nina."),
        ToolCall(
            "DraftExternalMessage",
            {
                "platform": "email",
                "account": fixture.address,
                "to": ["nina@fabrikam.com"],
                "subject": "Fabrikam pilot starts Monday",
                "body": "Hi Nina,\n\nThe Fabrikam pilot starts Monday.\n\nDana",
            },
        ),
        when=asking,
    )
    fixture.model.reply(card_tour.say("It waits for your Send.", end_turn=True), when=asking)
    return {"scripted": f"the chat asking {ASK!r}"}


def _hold_landed_send(fixture: AcrossRestart) -> dict[str, object]:
    fixture.google.answer_hold = _SavingHold(fixture.google, fixture.run_folder / SAVED)
    return {"holding": "the next send's answer, once it landed in Sent"}


SCENARIOS = {
    "email-nina": _email_nina,
    "hold-landed-send": _hold_landed_send,
}
