"""Five-tier tool loop and message-flood circuit breaker for agent runs."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

type LoopTier = Literal[
    "none",
    "identical_repeat",
    "tolerant_repeat",
    "changing_result",
    "progress_cap",
    "message_flood",
]
type LoopAction = Literal["continue", "nudge", "stop"]

SEND_TO_USER_TOOL = "SendToUser"

DEFAULT_TOLERANT_TOOLS: frozenset[str] = frozenset(
    {
        "CheckSubagent",
        "ListDownloads",
        "Read",
        "ReadPageElements",
        "ReadReferences",
        "RecallMemory",
        "SearchAppActions",
        "SearchFiles",
        "SearchPastChats",
        "WebFetch",
        "WebSearch",
    }
)


DEFAULT_PROGRESS_EXEMPT_TOOLS: frozenset[str] = frozenset({"GetDynamicTools"})


@dataclass(frozen=True)
class LoopVerdict:
    """Decision returned after inspecting a tool call or outbound message."""

    tier: LoopTier
    action: LoopAction
    count: int
    reminder: str | None


_CONTINUE = LoopVerdict(tier="none", action="continue", count=0, reminder=None)


@dataclass(frozen=True)
class LoopPolicyConfig:
    """Thresholds for each tier of the loop circuit breaker."""

    identical_repeat_limit: int = 2
    tolerant_repeat_limit: int = 4
    changing_result_limit: int = 6
    progress_cap_limit: int = 20
    message_flood_limit: int = 8
    tolerant_tools: frozenset[str] = DEFAULT_TOLERANT_TOOLS
    progress_exempt_tools: frozenset[str] = DEFAULT_PROGRESS_EXEMPT_TOOLS


def canonical_hash(value: object) -> str:
    """Return a stable SHA-256 digest after normalizing JSON strings and key order."""
    normalized: object = value
    if isinstance(value, str):
        try:
            normalized = json.loads(value)
        except ValueError:
            normalized = value
    encoded = json.dumps(
        normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str
    )
    return hashlib.sha256(encoded.encode("utf-8", "surrogatepass")).hexdigest()


def _exact_reminder(tool: str, count: int, *, action: LoopAction) -> str:
    if action == "stop":
        return (
            f"Stopped {tool}: identical arguments and output repeated {count} times in a row. "
            "Change strategy, inspect the blocker, or synthesize what you already have."
        )
    return (
        f"{tool} returned the exact same output {count} times in a row with identical arguments. "
        "Do not repeat the same call unchanged; change arguments, use another tool, or move on."
    )


def _changing_result_reminder(tool: str, count: int, *, action: LoopAction) -> str:
    if action == "stop":
        return (
            f"Stopped {tool}: called {count} times with identical arguments without state "
            "progress even though the output changed. Stop polling or spinning and summarize "
            "what you found."
        )
    return (
        f"{tool} has been called {count} times with identical arguments without state progress "
        "(even with changing output). Avoid spinning on polling or pagination; advance the task "
        "or wrap up with your current findings."
    )


def _progress_cap_reminder(count: int, *, action: LoopAction) -> str:
    if action == "stop":
        return (
            f"Stopped after {count} consecutive tool turns without meaningful state progress. "
            "Wrap up now and report your findings and any blocker."
        )
    return (
        f"{count} consecutive tool turns have run without meaningful state progress. "
        "Stop exploring unchanged paths and wrap up with your current findings or explain the "
        "blocker."
    )


def _message_flood_reminder(kind: Literal["send_to_user", "assistant"], count: int) -> str:
    target = SEND_TO_USER_TOOL if kind == "send_to_user" else "assistant"
    return (
        f"Stopped message flood: {count} consecutive {target} messages without an intervening "
        "user turn or distinct tool progress. End the turn or make concrete tool progress before "
        "messaging again."
    )


def _pick_verdict(*candidates: LoopVerdict | None) -> LoopVerdict:
    stops = [item for item in candidates if item is not None and item.action == "stop"]
    if stops:
        return stops[0]
    nudges = [item for item in candidates if item is not None and item.action == "nudge"]
    if nudges:
        return nudges[0]
    return _CONTINUE


@dataclass
class LoopPolicyTracker:
    """Stateful 5-tier loop and message-flood detector for a single run."""

    config: LoopPolicyConfig = field(default_factory=LoopPolicyConfig)
    _last_exact_key: tuple[str, str, str] | None = field(default=None, init=False)
    _exact_streak: int = field(default=0, init=False)
    _same_args_counts: dict[tuple[str, str], int] = field(
        default_factory=dict[tuple[str, str], int], init=False
    )
    _no_progress_steps: int = field(default=0, init=False)
    _in_turn: bool = field(default=False, init=False)
    _turn_id: object = field(default=None, init=False)
    _turn_counted_no_progress: bool = field(default=False, init=False)
    _turn_made_progress: bool = field(default=False, init=False)
    _message_streak: int = field(default=0, init=False)
    _last_verdict: LoopVerdict = field(default=_CONTINUE, init=False)

    @property
    def last_verdict(self) -> LoopVerdict:
        return self._last_verdict

    @property
    def no_progress_steps(self) -> int:
        return self._no_progress_steps

    @property
    def message_streak(self) -> int:
        return self._message_streak

    def begin_turn(self, turn_id: object = None) -> None:
        """Start one assistant tool turn so parallel calls count as one progress-cap step."""
        if self._in_turn and turn_id is not None and turn_id == self._turn_id:
            return
        self._in_turn = True
        self._turn_id = turn_id
        self._turn_counted_no_progress = False
        self._turn_made_progress = False

    def record_user_turn(self) -> None:
        """Reset loop and message counters when the user gives a fresh turn or direction."""
        self._last_exact_key = None
        self._exact_streak = 0
        self._same_args_counts.clear()
        self._no_progress_steps = 0
        self._in_turn = False
        self._turn_id = None
        self._turn_counted_no_progress = False
        self._turn_made_progress = False
        self._message_streak = 0
        self._last_verdict = _CONTINUE

    def record_message(
        self, *, kind: Literal["send_to_user", "assistant"] = "send_to_user"
    ) -> LoopVerdict:
        """Record an outbound user-visible or assistant message and enforce Tier 5."""
        self._message_streak += 1
        if self._message_streak >= self.config.message_flood_limit:
            verdict = LoopVerdict(
                tier="message_flood",
                action="stop",
                count=self._message_streak,
                reminder=_message_flood_reminder(kind, self._message_streak),
            )
        else:
            verdict = LoopVerdict(
                tier="none", action="continue", count=self._message_streak, reminder=None
            )
        self._last_verdict = verdict
        return verdict

    def before_tool_call(
        self,
        tool: str,
        arguments: str | Mapping[str, object],
        *,
        made_progress: bool = False,
    ) -> LoopVerdict:
        """Check whether executing this call would exceed a hard stop tier."""
        if tool == SEND_TO_USER_TOOL:
            next_count = self._message_streak + 1
            if next_count >= self.config.message_flood_limit:
                return LoopVerdict(
                    tier="message_flood",
                    action="stop",
                    count=next_count,
                    reminder=_message_flood_reminder("send_to_user", next_count),
                )
            return _CONTINUE
        args_key = (tool, canonical_hash(arguments))
        next_same_args = self._same_args_counts.get(args_key, 0) + 1
        if next_same_args > self.config.changing_result_limit:
            return LoopVerdict(
                tier="changing_result",
                action="stop",
                count=next_same_args,
                reminder=_changing_result_reminder(tool, next_same_args, action="stop"),
            )
        same_turn_already_accounted = self._in_turn and (
            self._turn_counted_no_progress or self._turn_made_progress
        )
        if (
            not made_progress
            and not same_turn_already_accounted
            and tool not in self.config.progress_exempt_tools
            and self._no_progress_steps >= self.config.progress_cap_limit
        ):
            next_steps = self._no_progress_steps + 1
            return LoopVerdict(
                tier="progress_cap",
                action="stop",
                count=next_steps,
                reminder=_progress_cap_reminder(next_steps, action="stop"),
            )
        return _CONTINUE

    def record_tool_call(
        self,
        tool: str,
        arguments: str | Mapping[str, object],
        result: object,
        *,
        ok: bool = True,
        made_progress: bool = False,
    ) -> LoopVerdict:
        """Record a completed tool call and return the highest-priority tier verdict."""
        if tool == SEND_TO_USER_TOOL:
            return self.record_message(kind="send_to_user")

        args_hash = canonical_hash(arguments)
        result_hash = canonical_hash(result)
        exact_key = (tool, args_hash, result_hash)
        if exact_key == self._last_exact_key:
            self._exact_streak += 1
        else:
            self._last_exact_key = exact_key
            self._exact_streak = 1

        if ok and made_progress and self._exact_streak == 1:
            self._no_progress_steps = 0
            if self._in_turn:
                self._turn_made_progress = True
                self._turn_counted_no_progress = False
            self._same_args_counts.clear()
            self._message_streak = 0
            self._last_verdict = _CONTINUE
            return _CONTINUE

        if ok and self._exact_streak == 1:
            self._message_streak = 0

        args_key = (tool, args_hash)
        same_args_count = self._same_args_counts.get(args_key, 0) + 1
        self._same_args_counts[args_key] = same_args_count
        progress_exempt = tool in self.config.progress_exempt_tools
        counted_step = False
        if not progress_exempt:
            if not self._in_turn:
                self._no_progress_steps += 1
                counted_step = True
            elif not self._turn_made_progress and not self._turn_counted_no_progress:
                self._no_progress_steps += 1
                self._turn_counted_no_progress = True
                counted_step = True

        verdict = self._evaluate(
            tool,
            same_args_count,
            tolerant=tool in self.config.tolerant_tools,
            check_progress_cap=counted_step,
        )
        self._last_verdict = verdict
        return verdict

    def _evaluate(
        self,
        tool: str,
        same_args_count: int,
        *,
        tolerant: bool,
        check_progress_cap: bool = True,
    ) -> LoopVerdict:
        exact_limit = (
            self.config.tolerant_repeat_limit if tolerant else self.config.identical_repeat_limit
        )
        exact_tier: LoopTier = "tolerant_repeat" if tolerant else "identical_repeat"
        exact_verdict: LoopVerdict | None = None
        if self._exact_streak >= exact_limit:
            action: LoopAction = "stop" if self._exact_streak > exact_limit else "nudge"
            exact_verdict = LoopVerdict(
                tier=exact_tier,
                action=action,
                count=self._exact_streak,
                reminder=_exact_reminder(tool, self._exact_streak, action=action),
            )

        changing_verdict: LoopVerdict | None = None
        if same_args_count >= self.config.changing_result_limit:
            action = "stop" if same_args_count > self.config.changing_result_limit else "nudge"
            changing_verdict = LoopVerdict(
                tier="changing_result",
                action=action,
                count=same_args_count,
                reminder=_changing_result_reminder(tool, same_args_count, action=action),
            )

        progress_verdict: LoopVerdict | None = None
        if check_progress_cap and self._no_progress_steps >= self.config.progress_cap_limit:
            action = "stop" if self._no_progress_steps > self.config.progress_cap_limit else "nudge"
            progress_verdict = LoopVerdict(
                tier="progress_cap",
                action=action,
                count=self._no_progress_steps,
                reminder=_progress_cap_reminder(self._no_progress_steps, action=action),
            )

        return _pick_verdict(exact_verdict, changing_verdict, progress_verdict)
