"""How a run counts a call, as each tool declares it where it registers (`InARun`,
`register(in_a_run=...)`), and the rules the harness reads of it: a call that is progress for the
loop guards (`makes_progress`), and one that only keeps Atlas's own records (`keeps_records`).
What the task waits on once a call ended the run is declared beside `ends_run` (`WaitsOn`)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

# The registry imports this module, so each rule reads a tool's declaration when it is asked.
from atlas.tools import registry
from atlas.tools.acts import acts
from atlas.tools.tool_effects import ByArguments, holds

# What the task waits on once a call that ended the run worked: the user's answer to a question or
# card, or a sign-in on the cloud computer.
type WaitsOn = Literal["answer", "sign-in"]


@dataclass(frozen=True)
class InARun:
    """How the run a call is in counts it, declared where its tool registers. The default is a
    call that only reads for the loop guards and brings back something the words after it may
    report."""

    progress: ByArguments = False
    """Beyond a call that acts, a working call changes something, and so is progress for the
    failures before it (Hermes's MUTATING_TOOL_NAMES and PROGRESS_RESET_TOOL_NAMES)."""

    honest_waiting: bool = False
    """A call is honest waiting (on Subagents, a recording, a sign-in or question for the user, a
    background command), which the loop guards never count (`loop_guards.exempt`)."""

    failure_tolerant: bool = False
    """Its failures are normal work output, so failing with different arguments is diagnosis,
    never set aside (Hermes's FAILURE_TOLERANT_TOOL_NAMES)."""

    speaks: bool = False
    """A call is Atlas talking to the user, a send or a reaction (`speaking`)."""

    keeps_records: ByArguments = False
    """A call only keeps Atlas's own records, whose results it never tells the user (the Status
    line, its to-do list, its Open items, a follow-up routine of its own), so the words a run
    ends on are about that bookkeeping (`speaking`)."""


def makes_progress(name: str, args: Mapping[str, Any]) -> bool:
    """Whether a working call of the tool named `name` is progress for the loop guards: it acts
    for the user (`acts`), or changes something as its tool declares (`InARun.progress`)."""
    return acts(name, args) or holds(registry.in_a_run(name).progress, dict(args))


def keeps_records(name: str, args: Mapping[str, Any]) -> bool:
    """Whether the call only keeps Atlas's own records, as its tool declares
    (`InARun.keeps_records`)."""
    return holds(registry.in_a_run(name).keeps_records, dict(args))
