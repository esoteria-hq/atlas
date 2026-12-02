"""The cloud computer's lifecycle as the user sees it, and who holds its mouse and keyboard,
declared once: the machine broker answers in these stages, the engine keeps the last one it heard
and stamps it on every `computer.update` to every session it told before, and the wire contract
names the same set (Grok Bot's `SandBoxRunState`;
.scratch/state-machines/issues/14-cloud-computer-state.md); and what the engine answers a presence
report, Grok Bot's `intent_action` and `intent_reason`
(~/code/atlas-studies/grokbot/changelog/trace-D.md:124-129; issue 19)."""

from dataclasses import dataclass
from typing import Literal, get_args

# sleeping: stopped or hibernated until work needs it. starting: the machine is starting, or its
# service isn't answering yet. recovering: back from sleep, checking which of its tasks still
# stand. updating: taking a new release as it wakes. ready: awake for work. out_of_hours: past
# this month's awake hours. unavailable: it can't be reached or started (the broker says why).
type ComputerLifecycle = Literal[
    "sleeping", "starting", "recovering", "updating", "ready", "out_of_hours", "unavailable"
]
STAGES: tuple[ComputerLifecycle, ...] = get_args(ComputerLifecycle.__value__)


def stage_of(word: object) -> ComputerLifecycle | None:
    """`word` as a stage of the lifecycle; None when it names none."""
    for stage in STAGES:
        if stage == word:
            return stage
    return None


# On its way to ready: ask again shortly.
WAKING: frozenset[ComputerLifecycle] = frozenset({"starting", "recovering", "updating"})

# What a session's update says instead while the cloud computer is ready: another session holds
# its browser, or the user took over.
type ComputerActivity = Literal[
    "waiting_for_turn",
    "rep_has_control",  # allow-word: rep - the wire's word
]
type ComputerState = ComputerLifecycle | ComputerActivity

# Who holds the mouse and keyboard of a task's browser: Atlas, or the user from Take over (or a
# demonstration starting, or a recording pausing) until their Hand back on any device.
type HeldBy = Literal["atlas", "user"]


# What the engine did with a presence report (Grok Bot's `intent_action`, cited above): nothing,
# found a start already under way, woke the cloud computer early now, or was refused.
type PresenceAction = Literal["none", "in_flight", "woken", "refused"]
# Why (Grok Bot's `intent_reason`). none: it is awake already (or always on, with no machine
# broker), the chat never used it since the engine started, or a report less than a minute ago
# asked already (within that minute a refusal is said again instead). in_flight and woken: the
# stage the start is at. refused: the month's hours are used, or it can't be woken (no cloud
# computer, its usage or pricing unknown, or the broker says it can't start).
type PresenceReason = Literal[
    "awake",
    "unused",
    "too_soon",
    "starting",
    "recovering",
    "updating",
    "out_of_hours",
    "unavailable",
]


@dataclass(frozen=True)
class PresenceAnswer:
    action: PresenceAction
    reason: PresenceReason
