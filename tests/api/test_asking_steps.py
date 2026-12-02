"""The step a run records when Atlas asks the rep something (a question, a Connect card) says what
Atlas did in the rep's words, never the instruction its result gives the model. A chat never
shows it (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md); its Trace keeps it."""

from tests.api.rpc import Rpc
from tests.api.tool_runs import steps
from tests.api.widgets import ask
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def _step_said(rpc: Rpc, fake_openai: FakeOpenAI, call: ToolCall) -> str:
    fake_openai.reply(call)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Draft the Acme renewal")
    [done] = steps(session)
    assert done["ok"] is True
    return str(done["summary"])


def test_a_question_step_says_atlas_asked_the_rep(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    said = _step_said(
        rpc,
        fake_openai,
        ask("Which contract version?", ["Current", "Previous"]),
    )
    assert said == "Asked you; your answer carries this work on."


def test_a_connect_card_step_says_what_it_asked_the_rep(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    said = _step_said(
        rpc,
        fake_openai,
        ToolCall("AskToConnect", {"connector": "hubspot", "why": "to update the Acme deal"}),
    )
    assert said == "Asked you to connect HubSpot; your answer carries this work on."
