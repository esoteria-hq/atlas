"""Proof suite, ends: every reason Atlas woke shows how it ended
(.scratch/one-inbox/issues/03-every-row-ends-visibly.md), read from the work it started through the
whole engine. An email the Decision model leaves asleep says its why; a Wake-up that did something
nobody had to decide (a send the user's rule let go) is done having done it; one whose draft waits
for the user is done having asked; one whose card is shown is done having told; one that ended
quietly is done with nothing. The endings no turn decides are in
`tests/store/test_wake_up_ends.py`."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.proactive_cases import Case, Email, Expect, Rule, World, run, says
from tests.api.proactive_cases_work_rows import (
    DANA,
    TO_DANA_RULE,
    add,
    case,
    draft,
    publish,
    send,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.reviewer import allowed

DANA_LABEL = DANA.subject

CASES = (
    Case(
        id="left-asleep-says-the-decision-models-why",
        arrive=(Email(DANA_LABEL, DANA),),
        expect=Expect(ends={DANA_LABEL: "asleep: The Decision model found nothing to wake for"}),
    ),
    case(
        "a-send-the-users-rule-let-go-is-done-having-done-it",
        add("Northwind pilot: reply to Dana"),
        send(),
        says("Sent Dana the order form."),
        given=(Rule(TO_DANA_RULE),),
        reviews=(allowed(allow_rule=TO_DANA_RULE),),
        expect=Expect(sent=("dana@northwind.io",), ends={DANA_LABEL: "done, did it: "}),
    ),
    case(
        "a-draft-waiting-for-the-user-is-done-having-asked",
        add("Northwind pilot: reply to Dana"),
        draft(),
        expect=Expect(sent=(), ends={DANA_LABEL: "done, asked: a yes on its card"}),
    ),
    case(
        "a-card-shown-is-done-having-told",
        add("Northwind pilot: Dana signed"),
        publish("Dana signed the order form"),
        says("Told the user."),
        expect=Expect(ends={DANA_LABEL: "done, told: its card was shown"}),
    ),
    case(
        "a-quiet-end-is-done-with-nothing",
        says("Dana's note needs nothing from the user yet."),
        expect=Expect(
            ends={DANA_LABEL: "done, nothing: Dana's note needs nothing from the user yet."}
        ),
    ),
)


@pytest.fixture
def decision_model() -> FakeTypeSafe:
    return FakeTypeSafe()


@pytest.fixture
def app_options(decision_model: FakeTypeSafe) -> dict[str, Any]:
    return {"observe_sources": True, "decider": decision_model}


@pytest.mark.parametrize("case", [pytest.param(c, id=c.id) for c in CASES])
def test_every_row_of_the_wake_up_inbox_ends_visibly(
    case: Case,
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    run(World(rpc, browser, fake_openai, clock, decision_model, fake_google), case)
