"""How a compression summary is scored: which planted facts it keeps word for word."""

from typing import Any

type Json = dict[str, Any]


def scored(name: str, summary: str, facts: list[str]) -> Json:
    """The case's result: the facts the summary lost, and whether it kept them all."""
    lost = [fact for fact in facts if fact.lower() not in summary.lower()]
    return {"case": name, "passed": not lost, "lost": lost, "summary_chars": len(summary)}
