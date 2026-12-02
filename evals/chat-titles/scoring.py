"""Scores one title answer: a case with a topic passes when the answer names a title, a case
without one when it names none (the no-topic placeholder)."""

from typing import Any


def scored(name: str, has_topic: bool, answer: str) -> dict[str, Any]:
    from atlas.harness.titles import named

    title = named(answer)
    return {
        "case": name,
        "passed": (title is not None) == has_topic,
        "has_topic": has_topic,
        "title": title,
        "answer": answer,
    }
