"""Grok Bot's product words, which a Subagent prompt rebuilt from its helpers never carries: its
name, Cursor's, its box and the box's /workspace (atlas/harness/subagent_prompt_sources.md)."""

import re

# "box" only as Grok Bot's machine; "cursor" in lower case is the pointer, not the company.
_GROK_WORDS = re.compile(r"\bGrok\b|\bCursor\b|/workspace|\b(?:the|your|a|this) box\b|\bbox-")


def grok_words(instructions: str) -> list[str]:
    """Every Grok Bot product word in `instructions`."""
    return _GROK_WORDS.findall(instructions)
