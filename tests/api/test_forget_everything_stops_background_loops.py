"""Forget everything stops the engine's background loops while it runs: a loop that read the
user's data and awaits (the apps' admission asking the Decision model about an email) is cut off
there and keeps nothing, and every loop starts again once Forget everything has finished
(docs/adr/2026-11-09-forget-everything-holds-new-work.md)."""

from contextlib import closing
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.integrations.typesafe import Answers, Question
from atlas.store.db import connect
from tests.api.google_accounts import connect_google
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.table_scan import rows_holding
from tests.api.test_decision_model import decided
from tests.api.test_source_observers import gmail_tells_atlas
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.google_data import Mail

# What the email the admission was deciding on asked.
ASKED = "Could you send the Halvorsen quote by Thursday"


@dataclass
class HeldDecisions(FakeTypeSafe):
    """The Decision model, waiting on `hold` (once) before it answers."""

    hold: Hold | None = None

    async def decide(
        self, model: str, state: str, questions: dict[str, Question], *, within: float
    ) -> Answers:
        hold, self.hold = self.hold, None
        if hold is not None:
            await hold.reach()
        return await super().decide(model, state, questions, within=within)


@pytest.fixture
def decision_model() -> HeldDecisions:
    return HeldDecisions(yes={"buyer": 0.4})


@pytest.fixture
def app_options(decision_model: HeldDecisions) -> dict[str, Any]:
    return {"observe_sources": True, "decider": decision_model}


def _email(google: FakeGoogle, clock: MovableClock, thread: str, text: str) -> None:
    google.mailbox("dana@acme.com").add(
        Mail(
            thread,
            sender="Ola Halvorsen <ola@halvorsen.no>",
            subject="Quote",
            text=text,
            received=int(clock().timestamp() * 1000),
        )
    )


def test_an_email_the_admission_was_deciding_on_as_forget_everything_ran_is_kept_nowhere(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: HeldDecisions,
) -> None:
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "dana@acme.com")
    wait_calls(rpc, fake_openai, 1)
    fake_openai.fallback_reply("Nothing that needs the user.", when=lambda _body: True)
    deciding = Hold()
    decision_model.hold = deciding
    _email(fake_google, clock, "quote-thread", f"{ASKED}? Thanks, Ola")
    gmail_tells_atlas(account, clock)
    deciding.wait_reached()

    rpc.call("rep.forget")  # allow-word: rep - the method's name
    deciding.release()
    # A second email reaches the Decision model only once the admission's pass that read the
    # first has ended, whatever it kept.
    asked = len(decision_model.states)
    _email(fake_google, clock, "lunch-thread", "Lunch next week?")
    gmail_tells_atlas(account, clock)
    decided(decision_model, asked + 1)

    with closing(connect()) as database:
        assert rows_holding(database, ASKED) == {}
