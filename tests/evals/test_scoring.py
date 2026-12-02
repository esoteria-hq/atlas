"""The Compose evals' scorers on worked examples, and their engine driven by the fake OpenAI."""

from evals.engine import Press, engine
from evals.mailbox import MAIL
from evals.scoring import draft_problems, thread_verdict
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation


def _step(name: str, **arguments: str) -> dict[str, object]:
    payload = {"tool_call_id": name, "name": name, "arguments": arguments}
    return {"type": "tool.start", "payload": payload}


def _done(text: str) -> dict[str, object]:
    return {"type": "message.complete", "payload": {"text": text}}


def test_a_press_that_ends_on_the_expected_thread_passes_and_one_that_asks_does_not() -> None:
    right = Press([_step("ReadEmailThread", thread_id="t-a"), _done("Yes.")])
    wrong_last = Press(
        [
            _step("ReadEmailThread", thread_id="t-a"),
            _step("ReadEmailThread", thread_id="t-b"),
            _done("Yes."),
        ]
    )
    asked = Press([_step("ReadEmailThread", thread_id="t-a"), _step("ask_user"), _done("")])

    assert thread_verdict("t-a", right).passed
    assert not thread_verdict("t-a", wrong_last).passed
    assert not thread_verdict("t-a", asked).passed
    assert thread_verdict("ask", asked).passed
    assert not thread_verdict("ask", right).passed


def test_text_with_a_lead_in_a_closing_remark_markdown_or_quotes_is_not_text_to_type() -> None:
    assert draft_problems("Hi Sam,\n\nThursday at 2 works.\n\nVivek", ["Thursday"]) == []
    assert draft_problems("Here's a draft:\n\nThursday works.", []) == [
        'preamble: "Here\'s a draft:"'
    ]
    assert draft_problems("Thursday works.\n\nLet me know if you want changes.", []) == [
        "closing remark: 'Let me know if you want changes.'"
    ]
    assert draft_problems("**Thursday** works.", []) == ["markdown"]
    assert draft_problems('"Thursday works."', []) == ["wrapped in quotes"]
    assert draft_problems("Friday works.", ["Thursday"]) == ["doesn't say 'Thursday'"]


def test_the_eval_engine_presses_compose_and_sees_the_threads_read(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply(ToolCall("ReadEmailThread", {"thread_id": "t-demo-globex"}))
    fake_openai.reply("Yes to HubSpot, and SSO is included.")

    with engine("gpt-6-luna", MAIL, openai=fake_openai.client()) as atlas:
        press = atlas.press("answer his questions", {"app": "Google Chrome", "title": "Gmail"})

    assert press.threads_read == ["t-demo-globex"]
    assert press.answer == "Yes to HubSpot, and SSO is included."
    read = conversation(fake_openai.requests[1])[-1]["output"]
    assert "does Atlas work with HubSpot" in read
