"""The money check is told which field of its findings holds what it says, so recording them is
never refused for a field SubmitFinancialFindings doesn't take. Live, it put a note on a piece of
evidence (`source_note`, saying a search had found nothing; runs 2026-11-14-23-51-44-89437 and
2026-11-15-18-06-34-49553) and its assumptions inside `amount` (2026-11-15-19-46-15-40107), and
the engine refused each call: its prompt said "say so in your findings" and "with its amount
noted" without naming a field, and a piece of evidence said nothing of what it holds."""

import re
from typing import Any

from atlas.tools.declarations import declared_now
from tests.harness.test_prompt import prompt

type Json = dict[str, Any]


def _parameters() -> Json:
    tool = declared_now("SubmitFinancialFindings")
    assert tool is not None
    parameters: Json = tool.schema["parameters"]
    return parameters


def _properties(schema: Json) -> dict[str, Json]:
    properties: dict[str, Json] = schema["properties"]
    return properties


def test_a_piece_of_evidence_says_it_is_a_source_and_its_words_and_where_a_note_goes() -> None:
    evidence = _properties(_parameters()["$defs"]["Evidence"])

    assert set(evidence) == {"source", "quote"}
    assert all(spec.get("description") for spec in evidence.values()), evidence
    assert "uncertainty" in evidence["quote"]["description"]


def test_amount_says_its_assumptions_go_beside_it() -> None:
    assert "assumptions" in _properties(_parameters())["amount"]["description"]


def test_the_money_check_is_told_which_finding_holds_what_it_reports() -> None:
    text = prompt("financial", zone=None)

    assert re.findall(r"in your findings(?!' (?:uncertainty|reason))", text) == []
    assert "amount noted" not in text
