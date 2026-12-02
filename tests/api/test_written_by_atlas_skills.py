"""The two skills Atlas wrote itself (.scratch/skills-upgrade/spec.md, "Written by Atlas"):
`about-atlas`, which answers what Atlas is and does, and `payment-check`, which every invoice goes
through before Atlas recommends paying it. Both load by name in a real run; what the model
receives is the skill's text."""

from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI


def test_about_atlas_loads_by_name_with_atlas_own_facts(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": "about-atlas"}).result

    told = loaded["content"]
    assert "Read this before answering any question about what Atlas is" in loaded["description"]
    for fact in ("Dictate", "Compose", "Take over", "Hand back", "click-only", "What Atlas knows"):
        assert fact in told, fact


def test_payment_check_names_each_check_and_the_three_outcomes(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": "payment-check"}).result

    told = loaded["content"]
    assert "Read this before recommending any payment" in loaded["description"]
    for check in (
        "same vendor",
        "same amount",
        "invoice-number root",
        "earlier payment",
        "remittance",
        "look-alike sender domain",
    ):
        assert check in told, check
    for outcome in ("**Pay**", "**Hold and reconcile**", "**Hold for possible fraud**"):
        assert outcome in told, outcome
    assert "Checks:" in told
    assert "A search that failed" in told
