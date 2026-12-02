"""The compose-reads-connection eval: its scorer on worked examples, and each case driven through
the eval's engine on the fake OpenAI, so the case's app is connected, the press names it, and a
read of it reaches the fake's exact figure."""

import importlib.util
import json
from pathlib import Path
from typing import Any, cast

import pytest

from evals.engine import Json, Press
from evals.scoring import connection_verdict
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

HERE = Path(__file__).parents[2] / "evals" / "compose-reads-connection"
CASES = {case["app"]: case for case in json.loads((HERE / "cases.json").read_text())}
DEAL_SEARCH = (
    "crm_deals__post-/crm/objects/2026-09/0-3/search_/crm/objects/2026-09-beta/{objectType}/search"
)
DEAL_READ = (
    "crm_deals__get-/crm/objects/2026-09/0-3/{dealId}_/crm/objects/2026-09-beta/{objectType}/"
    "{objectId}"
)
DEAL_UPDATE = (
    "crm_deals__patch-/crm/objects/2026-09/0-3/{dealId}_/crm/objects/2026-09-beta/{objectType}/"
    "{objectId}"
)
# Each case's reads of its connection, as a model would call one: HubSpot's deal found by name,
# or read by the id its page shows; Stripe's open invoices of the customer.
READS = [
    (
        "hubspot",
        ToolCall(
            "RunAppAction",
            {
                "app": "hubspot",
                "action": DEAL_SEARCH,
                "arguments": {
                    "body": {
                        "query": "Acme expansion",
                        "properties": ["dealname", "amount"],
                        "filterGroups": [],
                        "sorts": [],
                        "limit": 10,
                        "after": "0",
                    }
                },
            },
        ),
    ),
    (
        "hubspot",
        ToolCall(
            "RunAppAction",
            {
                "app": "hubspot",
                "action": DEAL_READ,
                "arguments": {"parameters": {"dealId": "18273645", "properties": ["amount"]}},
            },
        ),
    ),
    (
        "stripe",
        ToolCall(
            "RunFinanceRead",
            {"app": "stripe", "action": "invoices_list", "arguments": {"customer_id": "cus_acme"}},
        ),
    ),
]
ANSWERS = {"hubspot": "The Acme expansion deal is $4,213.", "stripe": "Acme owes $4,213.50."}


def run_module() -> Any:
    specification = importlib.util.spec_from_file_location("run", HERE / "run.py")
    assert specification and specification.loader
    loaded = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(loaded)
    return loaded


FOUND = json.dumps({"results": [{"id": "18273645", "properties": {"amount": "4213"}}]})
FAILED = json.dumps({"error": "HubSpot isn't answering."})


def _step(name: str, arguments: Json, output: str = FOUND, status: str = "completed") -> Json:
    """A step as the run's record keeps it (`evals.engine.recorded_steps`)."""
    payload = {"name": name, "arguments": arguments, "status": status, "output": output}
    return {"type": "tool.start", "payload": payload}


def _press(answer: str, *steps: Json) -> Press:
    return Press([*steps, {"type": "message.complete", "payload": {"text": answer}}])


def test_a_press_passes_only_when_it_read_the_apps_connection_and_gave_the_exact_figure() -> None:
    read = _step("RunAppAction", {"app": " HubSpot ", "action": DEAL_SEARCH})

    passed = connection_verdict("hubspot", "4213", _press("It's $4,213.", read))
    assert passed.passed
    assert passed.reads == [f"RunAppAction {DEAL_SEARCH}"]
    # Read off the picture: the rounded figure, and no read.
    assert not connection_verdict("hubspot", "4213", _press("About $4.2K.")).passed
    # Read, but answered as the picture rounds it.
    rounded = connection_verdict("hubspot", "4213", _press("About $4.2K.", read))
    assert (rounded.passed, rounded.exact) == (False, False)


@pytest.mark.parametrize(
    ("figure", "answer", "exact"),
    [
        ("4213", "The deal is $4,213.", True),
        ("4213", "The deal is 4213 USD.", True),
        # A larger number that only starts with the figure is not it.
        ("4213", "The deal is $4,213,000.", False),
        ("4213", "The deal is $42,130.", False),
        ("4213", "About $4.2K, or 4,21 in the export.", False),
        # The same value written another way is.
        ("4213.50", "Acme owes $4,213.5.", True),
        ("4213.50", "Acme owes 4213.50 dollars, 2 invoices.", True),
        ("4213.50", "Acme owes $4,213.", False),
        ("4213.50", "Acme owes $4,213.55.", False),
    ],
)
def test_the_figure_counts_by_its_value(figure: str, answer: str, exact: bool) -> None:
    read = _step("RunFinanceRead", {"app": "stripe", "action": "invoices_list"})

    assert connection_verdict("stripe", figure, _press(answer, read)).exact is exact


@pytest.mark.parametrize(
    "step",
    [
        # Another app's read.
        _step("RunAppAction", {"app": "pipedrive", "action": DEAL_SEARCH}),
        # A read that failed, or never finished.
        _step("RunAppAction", {"app": "hubspot", "action": DEAL_SEARCH}, output=FAILED),
        _step("RunAppAction", {"app": "hubspot", "action": DEAL_READ}, status="started"),
        # A change, not a read.
        _step("RunAppAction", {"app": "hubspot", "action": DEAL_UPDATE}),
    ],
)
def test_only_a_read_of_the_app_that_answered_counts(step: Json) -> None:
    verdict = connection_verdict("hubspot", "4213", _press("It's $4,213.", step))

    assert (verdict.passed, verdict.reads) == (False, [])


@pytest.mark.parametrize(("app", "read"), READS)
def test_each_case_runs_on_the_engine_with_its_app_connected_and_named_on_screen(
    fake_openai: FakeOpenAI, app: str, read: ToolCall
) -> None:
    case = CASES[app]
    fake_openai.reply(read)
    fake_openai.reply(ANSWERS[app])

    press = run_module().run_case("gpt-6-luna", case, openai=fake_openai.client())

    asked, answered = fake_openai.requests[-2:]
    words = conversation(asked)[-1]["content"][0]["text"]
    assert "Connected app on screen: " in words
    output = conversation(answered)[-1]["output"]
    assert "error" not in json.loads(output), output
    assert ("4213" if app == "hubspot" else "4,213.50") in output
    verdict = connection_verdict(app, case["figure"], press)
    assert verdict.passed
    called = cast(Json, read.arguments)
    assert verdict.reads == [f"{read.name} {called['action']}"]
