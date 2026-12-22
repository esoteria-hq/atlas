"""What an outside coding program can't do: a turn it refuses, read from its own words, and a model
that isn't its vendor's."""

import re
from typing import Literal

from atlas.harness.code_advisor_pairing import ModelFamily, model_family

# Why a program couldn't do the turn, where Atlas has something to do about it: its plan is used up,
# nobody is signed in to it, or it no longer has the conversation it was asked to resume.
type Refusal = Literal["limit", "signed_out", "lost"]

# In the programs' own words: Claude Code 2.1.333, Codex 0.172.0, Antigravity 1.6.2.
_AT_ITS_LIMIT = re.compile(
    r"usage limit|hit your .{0,40}limit|reached your .{0,40}limit|out of usage|rate.?limit"
    r"|quota|resource.?exhausted",
    re.IGNORECASE,
)
_SIGNED_OUT = re.compile(
    r"authentication required|not (logged|signed) in|please run /login|401 unauthorized",
    re.IGNORECASE,
)
_LOST = re.compile(r"no (conversation|rollout) found", re.IGNORECASE)


def refusal_of(said: str) -> Refusal | None:
    """Why a program refused the turn, from what it said; None for any other failure."""
    if _LOST.search(said):
        return "lost"
    if _AT_ITS_LIMIT.search(said):
        return "limit"
    return "signed_out" if _SIGNED_OUT.search(said) else None


# The models a vendor's own program runs. The others take any vendor's.
_RUNS_ONLY: dict[str, ModelFamily] = {
    "claude_code": "claude",
    "codex": "openai",
    "antigravity": "gemini",
}


def takes_model(harness: str, model: str) -> bool:
    """Whether the program `harness` names can be started on `model`: not on one known to be
    another vendor's, as a chat that switched programs may still hold."""
    only, family = _RUNS_ONLY.get(harness), model_family(model)
    return only is None or family in (only, "other")
