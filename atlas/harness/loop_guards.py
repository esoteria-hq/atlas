"""Hermes's tool-call loop guardrails (`agent/tool_guardrails.py`, commit 517b5e1), kept per Task
since its latest direction (docs/adr/2026-10-14-long-tasks-are-guarded-as-hermes-guards-them.md)."""

import hashlib
import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, cast

from atlas.browser_state import (
    browser_tools,
    control_fingerprint,
    page_inputs,
    transfer_fingerprint,
)
from atlas.config import ExecutionPolicy
from atlas.harness.loop_policy import (
    SEND_TO_USER_TOOL,
    LoopPolicyConfig,
    LoopPolicyTracker,
    LoopVerdict,
)
from atlas.store import checkpoints, task_progress, tasks
from atlas.store.task_progress import Covers, Observation
from atlas.tools.registry import in_a_run, makes_progress

_POLLER_SUFFIXES = ("_get_result", "_poll")

_CYCLE_NOTE_LAPS = 3
_LONGEST_CYCLE = 4
_CYCLE_HISTORY = 64
_NAVIGATION_FAILURE_LIMIT = 2
_READ_HEAVY_TOOLSETS = frozenset({"round", "rolodex_check", "rolodex_reading", "child", "tidy_up"})
_READ_HEAVY_PROGRESS_CAP_LIMIT = 40
_STUCK_CLICK_TOOLS = frozenset({"ClickElement", "ClickPoint"})


def _stagnation_inputs() -> frozenset[str]:
    return page_inputs() - {"OpenUrl", "GoBack", "MoveInHistory"}


_MESSAGES = {
    "repeated_exact_failure_block": (
        "Blocked {tool}: the same tool call failed {count} times with identical arguments. "
        "Stop retrying it unchanged; change strategy or explain the blocker."
    ),
    "idempotent_no_progress_block": (
        "Blocked {tool}: this call returned the same result {count} times. "
        "Stop repeating it unchanged; use the result already provided or try a different query."
    ),
    "same_tool_failure_halt": (
        "Stopped {tool}: it failed {count} times on this task. "
        "Stop retrying the same failing tool path and choose a different approach."
    ),
    "repeated_exact_failure_warning": (
        "{tool} has failed {count} times with identical arguments. This looks like a loop; "
        "inspect the error and change strategy instead of retrying it unchanged."
    ),
    "idempotent_no_progress_warning": (
        "{tool} returned the same result {count} times. Use the result already provided "
        "or change the query instead of repeating it unchanged."
    ),
    "identical_call_streak_halt": (
        "Stopped {tool}: the same call with identical arguments returned the same result "
        "{count} times in a row. Stop repeating it unchanged; use the result already provided or "
        "change strategy."
    ),
    "identical_cycle_halt": (
        "Stopped {tool}: the same repeating cycle of tool calls (period {period}) with identical "
        "arguments and identical results has run {count} times. Repeating the batch unchanged is "
        "not progress; use the results already provided or change strategy."
    ),
    "loop_web_search_cap": (
        "Blocked WebSearch: this stretch of work has already made {cap} web searches, its limit. "
        "This looks like a runaway search loop. Work with the results you already have and give "
        "the user your answer."
    ),
}
_IDENTICAL_CALL_NOTICE = (
    "this is the {ordinal} consecutive identical call to {tool} with identical arguments "
    "returning the same result. Do not repeat it — change arguments, use a different tool, or "
    "proceed with what you have."
)
_IDENTICAL_CYCLE_NOTICE = (
    "the last {count} rounds repeated the same cycle of {period} tool calls (ending with {tool}) "
    "with identical arguments and identical results. Do not repeat the batch — change arguments, "
    "use a different tool, or proceed with what you have."
)
REFUSED_STEP = "Not run: Atlas was repeating itself."
MESSAGE_FLOOD_STOPPED = "Not run: Atlas was sending too many consecutive messages."
SEARCHES_SPENT = "Not run: Atlas had searched the web enough for now."
# What the user reads, so it names no tool; the run's own steps say which one repeated.
STALLED = (
    "I kept getting the same result, so I stopped. Tell me what to try next, or have me try again."
)


@dataclass(frozen=True)
class Refusal:
    """A call refused without running: its result for the model, what the user reads of the step,
    and whether the Task pauses because Atlas called an already refused call again."""

    output: str
    summary: str
    pause: bool = False


def exempt(name: str, *, waited: bool = False) -> bool:
    """Whether a call is honest waiting, never counted as a loop: a step that waited on a busy
    provider, a call its tool declares honest waiting (`InARun.honest_waiting`) or a poller."""
    return waited or in_a_run(name).honest_waiting or name.endswith(_POLLER_SUFFIXES)


def noted(output: str, note: str) -> str:
    """A call's result with a guardrail's `note`: inside it as `atlas_note` when it is a JSON
    object, so whatever reads the result still can; after it, as Hermes appends, otherwise."""
    if not note:
        return output
    parsed = _parsed(output)
    if isinstance(parsed, dict):
        return json.dumps(
            {**cast(dict[str, object], parsed), "atlas_note": note}, ensure_ascii=False
        )
    return f"{output}\n\n[Atlas note: {note}]"


@dataclass
class StuckPageTracker:
    """Tracks repeated identical clicks and reloads on an unchanged browser page."""

    warn_after: int = 2
    _clicks: dict[tuple[str, str], int] = field(default_factory=dict[tuple[str, str], int])
    _reloads: int = 0
    _loaded_url_signature: str | None = None

    def reset(self, *, loaded_url_signature: str | None = None) -> None:
        self._clicks.clear()
        self._reloads = 0
        self._loaded_url_signature = loaded_url_signature

    def record_unchanged(self, name: str, signature: str) -> str:
        """Record an unchanged browser action and return a stuck-page nudge when due."""
        if name in _STUCK_CLICK_TOOLS:
            key = (name, signature)
            count = self._clicks.get(key, 0) + 1
            self._clicks[key] = count
            if count >= self.warn_after:
                return (
                    f"The page stayed unchanged after {count} identical clicks on the same target. "
                    "Stop repeating the same click; inspect the page, try a different path or "
                    "control, or report blocked."
                )
        elif name == "OpenUrl" or (name == "MoveInHistory" and signature == _REFRESH_SIGNATURE):
            if name == "OpenUrl" and self._reloads == 0 and signature == self._loaded_url_signature:
                self._reloads = 2
            else:
                self._reloads += 1
            if self._reloads >= self.warn_after:
                return (
                    f"The page stayed unchanged after {self._reloads} reloads on the same page. "
                    "Stop repeating the same reload; try a different path or report blocked."
                )
        return ""


@dataclass
class _Counts:
    """Hermes's ToolCallGuardrailController state, replayed from a Task's stored observations."""

    policy: ExecutionPolicy
    exact_failures: dict[tuple[str, str], int] = field(default_factory=dict[tuple[str, str], int])
    tool_failures: dict[str, int] = field(default_factory=dict[str, int])
    progress: dict[tuple[str, str], bool] = field(default_factory=dict[tuple[str, str], bool])
    no_progress: dict[tuple[str, str], tuple[str, int]] = field(
        default_factory=dict[tuple[str, str], tuple[str, int]]
    )
    history: list[tuple[tuple[str, str], str]] = field(
        default_factory=list[tuple[tuple[str, str], str]]
    )
    refused: set[tuple[Covers, str, str]] = field(default_factory=set[tuple[Covers, str, str]])

    download_state: str | None = None
    control_states: dict[str, str] = field(default_factory=dict[str, str])
    browser_state: str | None = None
    unchanged_inputs: int = 0
    browser_refused: bool = False
    stuck_page: StuckPageTracker = field(init=False)

    def __post_init__(self) -> None:
        self.stuck_page = StuckPageTracker(warn_after=self.policy.repeat_warn_after)

    def replay(self, observation: Observation) -> str:
        key = (observation.name, observation.signature)
        if observation.refused:
            if (
                observation.name in _stagnation_inputs()
                and self.unchanged_inputs >= self.policy.repeat_refuse_after
            ):
                self.browser_refused = True
            self.refused.add(_covered(observation.refused, key))
            return ""
        return self._after(key, observation)

    def refusal(self, key: tuple[str, str]) -> tuple[Covers, str] | None:
        """Hermes's before_call, with the identical-streak and cycle halts as refusals of the call
        that would go on repeating: what the refusal covers, and its words for the model."""
        name = key[0]
        limit = self.policy.repeat_refuse_after
        if name in _stagnation_inputs() and self.unchanged_inputs >= limit:
            return "call", (
                f"Blocked {name}: {self.unchanged_inputs} browser inputs left the observed page "
                "unchanged. Inspect the page, wait for a specific condition, or diagnose the "
                "blocker before trying another input. Preserve completed independent work."
            )
        exact = 0 if self.progress.get(key) else self.exact_failures.get(key, 0)
        failure_limit = min(limit, _NAVIGATION_FAILURE_LIMIT) if name == "OpenUrl" else limit
        if exact >= failure_limit:
            return "call", _say("repeated_exact_failure_block", name, exact)
        record = self.no_progress.get(key)
        if record is not None and record[1] >= limit:
            return "call", _say("idempotent_no_progress_block", name, record[1])
        failures = self.tool_failures.get(name, 0)
        if not in_a_run(name).failure_tolerant and failures >= self.policy.tool_failure_stop_after:
            return "tool", _say("same_tool_failure_halt", name, failures)
        for period in range(1, _LONGEST_CYCLE + 1):
            laps = self._laps(period)
            if laps >= limit and self.history[-period][0] == key:
                if period == 1:
                    return "call", _say("identical_call_streak_halt", name, laps)
                return "call", _say("identical_cycle_halt", name, laps, period=period)
        return None

    def _after(self, key: tuple[str, str], observation: Observation) -> str:
        name, policy = observation.name, self.policy
        if observation.result.startswith("download:"):
            if (
                observation.changes
                and not observation.failed
                and self.download_state != observation.result
            ):
                self._browser_progress()
            self.download_state = observation.result
            return ""
        browser_note, browser_changed = self._browser_after(observation)
        if name == "WaitForPage" and not observation.failed:
            return ""
        self.history = [*self.history[-(_CYCLE_HISTORY - 1) :], (key, observation.result)]
        if observation.failed:
            if self.progress.pop(key, False):
                self.exact_failures.pop(key, None)
            exact = self.exact_failures[key] = self.exact_failures.get(key, 0) + 1
            failures = self.tool_failures[name] = self.tool_failures.get(name, 0) + 1
            self.no_progress.pop(key, None)
            if not in_a_run(name).failure_tolerant and failures >= policy.tool_failure_stop_after:
                return _say("same_tool_failure_halt", name, failures)
            if exact >= policy.repeat_warn_after:
                return _say("repeated_exact_failure_warning", name, exact)
            if failures >= policy.tool_failure_warn_after:
                return _recovery_hint(name, failures)
            return self._cycle_note(name)
        self.exact_failures.pop(key, None)
        self.tool_failures.pop(name, None)
        changed = observation.changes
        if observation.result.startswith("browser:"):
            changed = observation.changes and browser_changed
        if changed:
            self.progress.update(dict.fromkeys(self.exact_failures, True))
            self.tool_failures.clear()
            self.no_progress.clear()
            return self._cycle_note(name)
        if browser_note:
            return browser_note
        if name == "WaitForPage":
            return ""
        previous = self.no_progress.get(key)
        same = previous[1] + 1 if previous and previous[0] == observation.result else 1
        self.no_progress[key] = (observation.result, same)
        if same >= policy.repeat_warn_after:
            return _say("idempotent_no_progress_warning", name, same)
        return self._cycle_note(name)

    def _browser_after(self, observation: Observation) -> tuple[str, bool]:
        if observation.failed or not observation.result.startswith("browser:"):
            return "", False
        parts = observation.result.split(":")
        previous, self.browser_state = self.browser_state, parts[1]
        changed = previous != self.browser_state
        if len(parts) == 5:
            ref, actual, matched = parts[2:]
            before = self.control_states.get(ref)
            changed |= before != actual and (before is not None or matched == "1")
            self.control_states[ref] = actual
            if len(self.control_states) > 256:
                self.control_states.pop(next(iter(self.control_states)))
        if changed:
            loaded_url = observation.signature if observation.name == "OpenUrl" else None
            self._browser_progress(loaded_url_signature=loaded_url)
        elif observation.name in page_inputs():
            self.unchanged_inputs += 1
            stuck_note = self.stuck_page.record_unchanged(observation.name, observation.signature)
            if stuck_note:
                return stuck_note, False
            if self.unchanged_inputs >= self.policy.repeat_warn_after:
                return (
                    f"The observed page stayed unchanged after {self.unchanged_inputs} browser "
                    "inputs. A dispatched click or scroll is not proof of progress. Inspect "
                    "the result, wait for a specific condition, or change strategy."
                ), False
        return "", changed

    def _browser_progress(self, *, loaded_url_signature: str | None = None) -> None:
        self.unchanged_inputs = 0
        self.browser_refused = False
        self.stuck_page.reset(loaded_url_signature=loaded_url_signature)
        self.history.clear()
        self.no_progress.clear()
        self.refused = {entry for entry in self.refused if entry[1] not in browser_tools()}

    def _cycle_note(self, name: str) -> str:
        streak = self._laps(1)
        if streak >= _CYCLE_NOTE_LAPS:
            return _IDENTICAL_CALL_NOTICE.format(ordinal=_ordinal(streak), tool=name)
        for period in range(2, _LONGEST_CYCLE + 1):
            laps = self._laps(period)
            if laps >= _CYCLE_NOTE_LAPS:
                return _IDENTICAL_CYCLE_NOTICE.format(count=laps, period=period, tool=name)
        return ""

    def _laps(self, period: int) -> int:
        history = self.history
        if len(history) < period:
            return 0
        last = history[len(history) - period :]
        laps = 1
        while (base := len(history) - period * (laps + 1)) >= 0:
            if history[base : base + period] != last:
                break
            laps += 1
        return laps


@dataclass
class LoopGuard:
    """One run's guardrails: the Task's counts (read again whenever its direction changes) and the
    run's own web searches."""

    database: sqlite3.Connection
    task: tasks.Task | None
    policy: ExecutionPolicy
    web_searches: int = 0
    searched_out: bool = False
    _revision: str | None = None
    _counts: _Counts | None = None
    policy_tracker: LoopPolicyTracker = field(default_factory=LoopPolicyTracker)
    _local_browser_state: str | None = field(default=None, init=False)
    _local_stuck_page: StuckPageTracker = field(init=False)

    def __post_init__(self) -> None:
        self._local_stuck_page = StuckPageTracker(warn_after=self.policy.repeat_warn_after)
        if (
            self.task is not None
            and self.task.toolset in _READ_HEAVY_TOOLSETS
            and self.policy_tracker.config == LoopPolicyConfig()
        ):
            self.policy_tracker = LoopPolicyTracker(
                LoopPolicyConfig(progress_cap_limit=_READ_HEAVY_PROGRESS_CAP_LIMIT)
            )

    def begin_turn(self, turn_id: object = None) -> None:
        """Mark one assistant tool turn so parallel reads count as one progress-cap step."""
        self.policy_tracker.begin_turn(turn_id)

    def record_user_turn(self) -> None:
        """Reset 5-tier loop policy counters on a fresh user turn or direction."""
        self.policy_tracker.record_user_turn()
        self._local_browser_state = None
        self._local_stuck_page.reset()

    def record_assistant_message(self, *, has_tool_calls: bool) -> LoopVerdict:
        """Record a plain assistant message against the Tier 5 message-flood guard."""
        if has_tool_calls:
            return self.policy_tracker.last_verdict
        return self.policy_tracker.record_message(kind="assistant")

    def before(self, name: str, arguments: str) -> Refusal | None:
        """Refuse a call past the limits, or None to run it."""
        if name == "WebSearch":
            if self.web_searches >= self.policy.web_searches_per_run:
                message = _MESSAGES["loop_web_search_cap"].format(
                    cap=self.policy.web_searches_per_run
                )
                self.searched_out = True
                return Refusal(json.dumps({"error": message}), SEARCHES_SPENT, pause=False)
            self.web_searches += 1
        if name == "WaitForPage" or exempt(name):
            return None
        if self.task is not None:
            refusal = self._task_refusal(name, arguments)
            if refusal is not None:
                return refusal
        return self._policy_before(name, arguments)

    def _task_refusal(self, name: str, arguments: str) -> Refusal | None:
        assert self.task is not None
        counts = self._current()
        key = (name, _signature(arguments))
        found = counts.refusal(key)
        if found is None:
            return None
        covers, message = found
        output = json.dumps({"error": message}, ensure_ascii=False)
        if _covered(covers, key) in counts.refused or (
            name in _stagnation_inputs() and counts.browser_refused
        ):
            return Refusal(output, REFUSED_STEP, pause=True)
        observation = Observation(
            name=name, signature=key[1], result="", failed=False, changes=False, refused=covers
        )
        counts.replay(observation)
        task_progress.observe(self.database, self.task, self._revision or "", observation)
        return Refusal(output, REFUSED_STEP)

    def _policy_before(self, name: str, arguments: str) -> Refusal | None:
        progress = name == "Skill" or makes_progress(name, _asked(arguments))
        verdict = self.policy_tracker.before_tool_call(name, arguments, made_progress=progress)
        if verdict.action != "stop" or verdict.reminder is None:
            return None
        output = json.dumps({"error": verdict.reminder}, ensure_ascii=False)
        if verdict.tier == "message_flood":
            return Refusal(output, MESSAGE_FLOOD_STOPPED, pause=True)
        return Refusal(output, REFUSED_STEP, pause=False)

    def after(
        self,
        name: str,
        arguments: str,
        output: str,
        *,
        ok: bool,
        waited: bool = False,
    ) -> str:
        """Count a call that ran and return the note its result carries (`noted`), or ""."""
        asked = _asked(arguments)
        changes = makes_progress(name, asked)
        policy_note = (
            ""
            if name == "WaitForPage" or exempt(name, waited=waited)
            else self._policy_after(
                name, arguments, output, ok=ok, changes=name == "Skill" or changes
            )
        )
        if self.task is None or (name != "ListDownloads" and exempt(name, waited=waited)):
            local_note = self._local_browser_after(name, arguments, output, ok=ok)
            return local_note or policy_note
        counts = self._current()
        parsed = _parsed(output)
        result_hash = _hash(parsed)
        payload = cast(dict[str, object], parsed) if isinstance(parsed, dict) else {}
        result, changes = _observed_result(name, asked, payload, result_hash, changes=changes)
        if name == "ListDownloads" and counts.download_state == result:
            return ""
        observation = Observation(
            name=name,
            signature=_signature(arguments),
            result=result,
            failed=not ok,
            changes=changes,
            refused=None,
        )
        repeats = counts.replay(observation)
        task_progress.observe(self.database, self.task, self._revision or "", observation)
        return repeats or policy_note

    def _local_browser_after(self, name: str, arguments: str, output: str, *, ok: bool) -> str:
        if self.task is not None or not ok:
            return ""
        parsed = _parsed(output)
        payload = cast(dict[str, object], parsed) if isinstance(parsed, dict) else {}
        state = _browser_state_of(name, payload)
        if state is None:
            return ""
        if self._local_browser_state != state:
            self._local_browser_state = state
            loaded_url = _signature(arguments) if name == "OpenUrl" else None
            self._local_stuck_page.reset(loaded_url_signature=loaded_url)
            return ""
        return self._local_stuck_page.record_unchanged(name, _signature(arguments))

    def _policy_after(
        self,
        name: str,
        arguments: str,
        output: str,
        *,
        ok: bool,
        changes: bool,
    ) -> str:
        if name == SEND_TO_USER_TOOL:
            verdict = self.policy_tracker.record_message(kind="send_to_user")
            return verdict.reminder or "" if verdict.action != "continue" else ""
        verdict = self.policy_tracker.record_tool_call(
            name, arguments, output, ok=ok, made_progress=changes
        )
        if (
            verdict.tier in {"changing_result", "progress_cap", "message_flood"}
            and verdict.reminder
        ):
            return verdict.reminder
        return ""

    def _current(self) -> _Counts:
        assert self.task is not None
        revision = checkpoints.revision(self.database, self.task)
        if self._counts is None or revision != self._revision:
            if self._revision is not None:
                self.policy_tracker.record_user_turn()
            self._revision, self._counts = revision, _Counts(self.policy)
            for observation in task_progress.observations(self.database, self.task.id, revision):
                self._counts.replay(observation)
        return self._counts


def _covered(covers: Covers, key: tuple[str, str]) -> tuple[Covers, str, str]:
    name, signature = key
    return covers, name, signature if covers == "call" else ""


def _say(code: str, tool: str, count: int, **more: object) -> str:
    return _MESSAGES[code].format(tool=tool, count=count, **more)


def _recovery_hint(tool: str, count: int) -> str:
    common = (
        f"{tool} has failed {count} times on this task. This looks like a loop. Do not switch to "
        "text-only replies; keep using tools, but diagnose before retrying. First inspect the "
        "latest error/output and verify your assumptions. "
    )
    if tool == "Shell":
        return common + (
            "For Shell failures, run a small diagnostic such as `pwd && ls -la` in the same "
            "tool, then try an absolute path, a simpler command, a different working directory, "
            "or a different tool such as Read/WriteFile/EditFile."
        )
    return common + (
        "Try different arguments, a narrower query/path, an absolute path when relevant, or a "
        "different tool that can make progress. If the blocker is external, report the blocker "
        "after one diagnostic attempt instead of repeating the same failing path."
    )


def _page_of(name: str, payload: dict[str, object]) -> dict[str, object]:
    if name == "ManageBrowserTabs" and isinstance(payload.get("page"), dict):
        return cast(dict[str, object], payload["page"])
    return payload


def _browser_state_of(name: str, payload: dict[str, object]) -> str | None:
    if name not in page_inputs() | {"ReadPageElements", "WaitForPage", "ManageBrowserTabs"}:
        return None
    state = _page_of(name, payload).get("browser_state")
    return state if isinstance(state, str) and len(state) == 64 else None


def _observed_result(
    name: str,
    asked: Mapping[str, Any],
    payload: dict[str, object],
    result_hash: str,
    *,
    changes: bool,
) -> tuple[str, bool]:
    if name == "ListDownloads":
        progress = transfer_fingerprint(payload.get("downloads"))
        return "download:" + progress, bool(progress)
    state = _browser_state_of(name, payload)
    if state is None:
        return result_hash, changes
    result = "browser:" + state
    control = control_fingerprint(_page_of(name, payload), asked.get("ref"))
    return (f"{result}:{control}" if control else result), changes


def _ordinal(count: int) -> str:
    suffix = "th" if 11 <= count % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(count % 10, "th")
    return f"{count}{suffix}"


def _asked(arguments: str) -> Mapping[str, Any]:
    parsed = _parsed(arguments)
    return cast(dict[str, Any], parsed) if isinstance(parsed, dict) else {}


def _signature(arguments: str) -> str:
    parsed = _parsed(arguments)
    return _hash(cast(dict[str, Any], parsed) if isinstance(parsed, dict) else arguments)


def _parsed(text: str) -> object:
    try:
        return json.loads(text)
    except ValueError:
        return text


def _hash(value: object) -> str:
    canonical = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str
    )
    return hashlib.sha256(canonical.encode("utf-8", "surrogatepass")).hexdigest()


_REFRESH_SIGNATURE = _signature('{"action":"refresh"}')
