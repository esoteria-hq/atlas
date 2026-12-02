"""pages.changed for the model's health line (model.health), read again with no chat open and
no refocus: a model problem told and cleared names it once each, and the user's chat meeting a
model nobody can call names it."""

from contextlib import closing

from atlas.store import model_holds
from atlas.store.db import connect
from tests.api.page_change_cases import MODEL_OFF, model_noted, named_since
from tests.api.page_change_cases import app_options as app_options
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import quiet_for, until


def test_the_model_problem_told_and_cleared_names_model_once_each_and_a_retry_nothing(
    rpc: Rpc, clock: MovableClock
) -> None:
    rpc.event()
    since = clock.now.timestamp()

    model_noted(since)
    assert quiet_for(2.5, named_since(rpc, "model")), "a first background sighting tells nothing"
    model_noted(since + model_holds.TRY_EVERY)
    assert until(named_since(rpc, "model")), "the retry failing a minute on raises it"
    assert rpc.call("model.health")["problem"] == MODEL_OFF
    model_noted(since + 2 * model_holds.TRY_EVERY)
    assert quiet_for(2.5, named_since(rpc, "model")), "a retry that changes nothing tells nothing"
    with closing(connect()) as database:
        model_holds.works(database, now=since + 2 * model_holds.TRY_EVERY + 1)
    assert until(named_since(rpc, "model")), "the model working clears it"
    assert rpc.call("model.health")["problem"] is None


def test_the_users_chat_meeting_a_model_nobody_can_call_names_model(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    rpc.event()
    fake_openai.fail(402, message="Insufficient Balance")
    session = rpc.call("session.create")["session_id"]

    rpc.call("prompt.submit", {"session_id": session, "text": "Research Acme"})

    assert until(named_since(rpc, "model"))
