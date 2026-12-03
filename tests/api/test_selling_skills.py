"""New selling and finance skills replace Atlas's (ticket 12 in .scratch/skills-upgrade/issues/):
in a real run `business-finance` loads by name, and a replaced skill's old name, which an older
chat, routine or personal skill may still give, points at the skill that replaced it."""

import json

from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI
from tests.outside_words import words


def test_business_finance_loads_by_name(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    told = run_tool(fake_openai, rpc, "Skill", {"name": "business-finance"}).result["content"]

    assert "A card charge, its processor payout and the bank deposit" in told
    assert "QuickBooks (the `using-quickbooks` skill)" in told
    for absent in words("selling_skills"):
        assert absent not in told


def test_a_replaced_skill_name_points_at_the_skill_that_replaced_it(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    replaced = {
        "reconciliation": "business-finance",
        "invoice-collections": "business-finance",
        "paid-marketing": "advertising-campaigns",
        "social-content": "social-publishing",
    }
    for old, new in replaced.items():
        result = run_tool(fake_openai, rpc, "Skill", {"name": old}).result

        assert "content" not in result, old
        assert result["message"] == f"No skill is named {old}; {new} replaced it.", old
        assert result["matches"].splitlines()[0].startswith(f"- {new}:"), (old, result)


def test_the_replacing_skills_record_the_names_they_replaced() -> None:
    from atlas import paths

    def replaces(package: str) -> list[str]:
        record = json.loads((paths.bundled_skills_dir() / package / "SOURCE.json").read_text())
        return record.get("replaces", [])

    assert replaces("business-finance") == ["reconciliation", "invoice-collections"]
    assert replaces("advertising-campaigns") == ["paid-marketing"]
    assert replaces("social-publishing") == ["social-content"]
    assert replaces("lifecycle-email") == []
