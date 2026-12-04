"""The connector-guide evaluation works with a fresh profile."""

from evals.connector_guides.run import run_case
from tests.evals.test_connector_guides import CASE, leads
from tests.fakes.fake_openai import FakeOpenAI


def test_correct_answer_without_loading_the_guide_fails_guide_selection(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply(leads(0))
    fake_openai.reply(leads(2))
    fake_openai.reply("Three unique emails: anna@acme.com, ben@acme.com, cara@acme.com.")

    result = run_case(
        "gpt-6-luna", CASE, client=fake_openai.client(), requests=fake_openai.requests
    )

    assert result["workflow_passed"]
    assert not result["guide_passed"]
    assert not result["passed"]
