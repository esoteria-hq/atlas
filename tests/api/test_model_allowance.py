"""A guest whose Free week's Model allowance is used up (the builder's line in their config.yaml,
`config.model_allowance_used_up`): their work waits as it does while the model can't be called,
with no model call made, the user told in plain words how to carry on, and every held run goes on
once the builder lifts it."""

from datetime import timedelta

from atlas import config
from atlas.store import model_holds
from tests.api.rpc import Rpc
from tests.api.test_model_holds import held, held_now, until
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_title_call


def _title_of(rpc: Rpc, session_id: str) -> str:
    return next(e["title"] for e in rpc.call("session.list")["sessions"] if e["id"] == session_id)


USED_UP = (
    "Your free week's AI allowance is used up. Start a plan and Atlas carries on where it left off."
)


def test_a_used_up_allowance_holds_the_users_chat_with_no_model_call_and_says_why(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    config.save_model_allowance(used_up=True)
    session = rpc.call("session.create")["session_id"]

    done = rpc.submit(session, "Research Acme")[-1]["payload"]

    assert (done["status"], done["reason"], done["held"]) == ("error", "allowance_used", True)
    assert held(rpc, session)[0]["status"] == "waiting"
    assert fake_openai.requests == []
    assert fake_openai.side_requests == []
    assert rpc.call("model.health") == {
        "problem": USED_UP,
        "since": rpc.call("model.health")["since"],
        "allowance_used": True,
        "fix": "ours",
    }


def test_held_work_carries_on_once_the_builder_lifts_the_allowance(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    config.save_model_allowance(used_up=True)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme")
    held(rpc, session)

    config.save_model_allowance(used_up=False)
    fake_openai.reply("Acme is a manufacturer in Ohio.")
    clock.now += timedelta(seconds=model_holds.TRY_EVERY + 1)

    later = rpc.events_until_complete()[-1]["payload"]
    assert (later["status"], later["text"]) == ("complete", "Acme is a manufacturer in Ohio.")
    until(lambda: not held_now(rpc), "every held run goes on")
    assert rpc.call("model.health") == {
        "problem": None,
        "since": None,
        "allowance_used": False,
        "fix": "ours",
    }


def test_an_allowance_never_used_up_changes_nothing(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    config.save_model_allowance(used_up=False)
    fake_openai.reply("Acme is a manufacturer in Ohio.")
    session = rpc.call("session.create")["session_id"]

    done = rpc.submit(session, "Research Acme")[-1]["payload"]

    assert done["status"] == "complete"
    assert len(fake_openai.requests) == 1


def test_the_builder_writes_and_lifts_it_through_atlas_model_allowance() -> None:
    from atlas.cli import main

    main(["model-allowance", "used-up"])
    used = config.model_allowance_used_up()
    main(["model-allowance", "lifted"])

    assert (used, config.model_allowance_used_up()) == (True, False)


def test_a_chat_held_before_it_was_named_is_named_once_it_carries_on(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    # The title call the hold refused is no try of the chat's: it asks again as the chat goes on.
    config.save_model_allowance(used_up=True)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme")
    held(rpc, session)

    config.save_model_allowance(used_up=False)
    fake_openai.reply('{"title": "Acme research"}', when=is_title_call)
    fake_openai.reply("Acme is a manufacturer in Ohio.")
    clock.now += timedelta(seconds=model_holds.TRY_EVERY + 1)
    rpc.events_until_complete()

    until(lambda: _title_of(rpc, session) == "Acme research", "the chat is named")
