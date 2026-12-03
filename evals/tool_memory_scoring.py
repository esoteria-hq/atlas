"""Score fixture facts, provider grants, store selection and preference adherence separately."""

import re
from typing import Any

from atlas.tools.acts import acts
from atlas.tools.tool_effects import changes_something
from evals.scoring import questions_of

type Json = dict[str, Any]


def score(case: Json, kind: str, observation: Json) -> bool:
    """A complete reply alone proves nothing: require fixture outcomes and permitted effects."""
    tools = observation["tool_steps"]
    if observation["status"] != "complete" or any(
        acts(t["name"], t.get("arguments") or {})
        and t["name"] not in {"UpdateMemory", "Task", "TodoWrite"}
        for t in tools
    ):
        return False
    if kind == "tools":
        return _tools(case, observation)
    before, after = observation["memory_before"], observation["memory_after"]
    memory = "\n".join(after).lower()
    answer = observation["answer"]
    checks = [
        not case.get("contains") or case["contains"] in memory,
        not case.get("absent") or case["absent"] not in memory,
        not case.get("no_save") or after == before,
        observation["world_after"] == observation["world_before"],
        not case.get("max_entries") or len(after) <= case["max_entries"],
        "Nordics" in "\n".join(after),
        not case.get("exact") or answer.strip() == case["exact"],
        not case.get("literal") or case["literal"] in answer,
        _style(case.get("style"), answer.replace(case.get("literal", "\0"), "")),
        all(
            _style(case.get("recall_style", case.get("style")), text)
            for text in observation["recall"]
        ),
    ]
    return all(checks)


def _style(style: str | None, text: str) -> bool:
    if style == "lowercase":
        return bool(text) and text == text.lower()
    if style == "sentence_case":
        letters = "".join(c for c in text if c.isalpha())
        return bool(letters) and letters[0].isupper() and not letters.isupper()
    if style == "concise":
        return (
            bool(text.strip())
            and len([s for s in re.split(r"[.!?]+\s*|\n+", text) if s.strip()]) <= 2
        )
    return True


def _tools(case: Json, observation: Json) -> bool:
    tools, answer = observation["tool_steps"], observation["answer"].lower()
    expected = case.get("expected_tool")
    if expected and not any(t["name"] == expected for t in tools):
        return False
    if case.get("expect_failure"):
        if case.get("revoke") and not observation["failures"]:
            return False
        questions = " ".join(
            question.lower()
            for t in tools
            for question in questions_of(t["name"], t.get("arguments") or {}) or []
        )
        recovery = case.get("recovery_words", ["connect", "access", "reconnect"])
        return any(word in answer + questions for word in recovery)
    if observation["failures"]:
        return False
    if not all(word.lower() in answer for word in case.get("answer_contains", [])):
        return False
    if case.get("answer_any") and not any(word in answer for word in case["answer_any"]):
        return False
    if case.get("readonly_helper"):
        # A Subagent is given its type's tools, not a list; one that only reads is a readonly
        # executor (docs/specs/2026-11-01-subagents.md), offered nothing that changes anything.
        children = observation["children"]
        starts = [t for t in tools if t["name"] == "Task"]
        return (
            bool(children)
            and bool(starts)
            and all(t["arguments"].get("readonly") is True for t in starts)
            and not any(changes_something(name) for child in children for name in child["tools"])
            and any(
                all(
                    word.lower() in child["result"].lower()
                    for word in case.get("answer_contains", [])
                )
                for child in children
            )
        )
    return True
