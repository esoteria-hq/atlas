"""Direct Compose controls through the normal tool loop, including review on every step.

No model receives an invented instruction. Each decision is recomputed from this task's
recorded tool steps, including failures. An input is never submitted twice.

A control this can't tell apart is left to the model, on the press's ordinary tools and cards,
while nothing has been sent (a None here). Once an input may have gone through, only this answers.
"""

import json
import sqlite3
import uuid
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from atlas.harness import named_controls as controls
from atlas.harness import voice_scroll
from atlas.harness.compose_instructions import TO_READ
from atlas.harness.openai_stream_events import ModelReply, StreamPart, TextDelta
from atlas.store import mac_app_grants, tasks
from atlas.store.lifecycles import APPROVALS
from atlas.store.sessions import JsonObject, ToolCall
from atlas.tools.registry import (
    DRIVES_THE_USERS_COMPUTER,
    USERS_APPS,
    USERS_SCREEN_CONTROL,
    capability_names,
    compose_control,
)

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

_LIST = "ListComputerApps"
_READ = "ReadComputerAppState"
_CLICK = "ClickInComputerApp"
_SCROLL = "ScrollInComputerApp"
_UNCERTAIN_SCROLL = "I couldn’t verify the scroll. Check the app before trying again."
_CALL = "named_control_"
_PAIR_CLICK = _CALL + "pair_"
_UNCHECKED = "Atlas couldn’t check that action first, so it did nothing. Try again."
_MISSED = "I couldn’t verify that control. Check the app before trying again."
_UNREAD = "I couldn’t read that window. I didn’t change anything."
_CHANGED = "The window changed or is no longer active. I stopped."
_DENIED = "I don’t have permission to use this app for that request."
_ACCESS = "In System Settings › Privacy & Security › Accessibility, allow this copy of Atlas."
_MAC_OFF = "macOS denied access. " + _ACCESS
_CHECK_FIRST = "A click may have gone through. Check the app first. " + _ACCESS
_MODEL = "atlas-named-control"
# An app may show a change a moment after it takes the input: how often to read it for that
# (`mac_apps` waits before each reading after the first).
_READINGS = 4
# The most a press can take: the list, a permission, and a pair's two clicks, each read that often.
_MOST_STEPS = 3 + 2 * (1 + _READINGS)


def _say(text: str) -> ModelReply:
    return ModelReply(_MODEL, f"{TO_READ}\n{text}")


def _call(
    name: str,
    *,
    paired: bool = False,
    scroll_read: bool = False,
    again: bool = False,
    **args: object,
) -> ModelReply:
    prefix = _PAIR_CLICK if paired else _CALL
    if scroll_read:
        prefix += "scroll_read_"
    if again:
        prefix += compose_control.READ_AGAIN
    return ModelReply(
        _MODEL, "", tool_calls=[ToolCall(prefix + uuid.uuid4().hex, name, json.dumps(args))]
    )


@dataclass(frozen=True)
class Window:
    pid: int
    window: int
    bundle: str
    app: str
    title: str
    device: str

    def matches(self, item: JsonObject) -> bool:
        return (
            item.get("pid") == self.pid
            and item.get("bundle_id") == self.bundle
            and item.get("name") == self.app
            and item.get("checks_bundle_id") is True
            and item.get("active") is True
            and item.get("hidden") is False
        )

    def in_front(self, output: JsonObject) -> bool:
        app = cast(JsonObject | None, output.get("app"))
        window = cast(JsonObject | None, output.get("window"))
        return (
            output.get("machineId") == self.device
            and isinstance(app, dict)
            and self.matches(app)
            and isinstance(window, dict)
            and window.get("id") == self.window
        )

    def titled(self, title: str) -> bool:
        """The title a document has once it was changed keeps the one it had ("Notes — Edited")."""
        ours, now = self.title.strip().casefold(), title.strip().casefold()
        return ours == now or (bool(ours and now) and (ours in now or now in ours))

    def elements(self, output: JsonObject, *, acted: bool = False) -> list[JsonObject] | None:
        """What the window shows. `acted`: after an input, which may have marked its title."""
        elements = cast(list[JsonObject] | None, output.get("elements"))
        if (
            not self.in_front(output)
            or not (
                self.titled(output["window"].get("title") or "")
                if acted
                else (output["window"].get("title") or "") == self.title
            )
            or output.get("truncated") is not False
            or not isinstance(elements, list)
            or not isinstance(output.get("snapshot"), str)
            or not output["snapshot"]
        ):
            return None
        return elements

    def element(
        self, output: JsonObject, target: controls.Control, *, acted: bool = False
    ) -> JsonObject | None:
        return controls.find(self.elements(output, acted=acted) or [], target)

    def read(self, *, scroll: bool = False, again: bool = False) -> ModelReply:
        return _call(_READ, scroll_read=scroll, again=again, pid=self.pid, window=self.window)

    def leave(self, output: JsonObject) -> ModelReply | None:
        """Nothing was sent: the model may work in this window, but never follow the user out."""
        return None if self.in_front(output) else _say(_CHANGED)


def _place(output: JsonObject) -> JsonObject:
    """The window's identity and frame. `Window.titled` judges its title."""
    window = cast(JsonObject, output.get("window") or {})
    return {key: value for key, value in window.items() if key != "title"}


def _settling(tail: list[tuple[str, JsonObject]]) -> tuple[list[tuple[str, JsonObject]], int]:
    """The steps with only the latest reading after each input, and how many the last one took."""
    kept: list[tuple[str, JsonObject]] = []
    readings = 0
    for step in tail:
        if step[0] == _READ and kept and kept[-1][0] == _READ:
            kept[-1] = step
            readings += 1
        else:
            kept.append(step)
            readings = 1
    return kept, readings


def _unchanged(target: controls.Control, item: JsonObject, value: int) -> ModelReply:
    return _say(
        f"I clicked {target.spelling(item)}, but it still looks {target.word(value)}. "
        "Check it before trying again."
    )


def _verified(
    window: Window,
    target: controls.Control,
    before: JsonObject,
    after: JsonObject,
    readings: int,
) -> ModelReply:
    item = window.element(after, target, acted=True)
    old = window.element(before, target)
    if (
        not old
        or not item
        or before.get("snapshot") == after.get("snapshot")
        or _place(before) != _place(after)
        or any(
            old.get(key) != item.get(key)
            for key in ("role", "title", "description", "frame", "parent")
        )
    ):
        return _say(_MISSED)
    if target.role == "AXButton":
        return _say(f"I pressed {target.spelling(item)}. I couldn’t verify the effect.")
    initial = controls.binary(old.get("value"))
    value = controls.binary(item.get("value"))
    if value is None or initial is None:
        return _say(_MISSED)
    if value == initial:
        if readings < _READINGS:
            return window.read(again=True)
        return _unchanged(target, item, value)
    return _say(f"{target.spelling(item)} is {target.word(value)}.")


def _origin(window: Window, step: tuple[str, JsonObject]) -> bool:
    name, listed = step
    apps = cast(list[JsonObject] | None, listed.get("apps"))
    if name != _LIST or listed.get("machineId") != window.device or not isinstance(apps, list):
        return False
    found = [a for a in apps if a.get("pid") == window.pid]
    return len(found) == 1 and window.matches(found[0])


def _input(window: Window, target: controls.Control, before: JsonObject) -> ModelReply | None:
    first = window.element(before, target)
    if not first:
        return window.leave(before)
    if target.role != "AXButton":
        initial = controls.binary(first.get("value"))
        if initial is None:
            return None
        if initial == target.desired:
            return _say(f"{target.spelling(first)} is already {target.word(initial)}.")
    return _call(
        _CLICK,
        pid=window.pid,
        window=window.window,
        element=first["id"],
        snapshot=before["snapshot"],
    )


def _action(
    window: Window, target: controls.Control, tail: list[tuple[str, JsonObject]], readings: int
) -> ModelReply | None:
    match [name for name, _ in tail]:
        case ["ReadComputerAppState"]:
            return _input(window, target, tail[0][1])
        case ["ReadComputerAppState", "ClickInComputerApp"]:
            return window.read()
        case ["ReadComputerAppState", "ClickInComputerApp", "ReadComputerAppState"]:
            return _verified(window, target, tail[0][1], tail[2][1], readings)
        case _:
            return _say(_MISSED)


@dataclass(frozen=True)
class _Reading:
    snapshot: str
    items: list[JsonObject]
    values: list[int]
    window: object

    def follows(self, previous: "_Reading", changed: int | None) -> bool:
        """The same controls as `previous`, with `changed` alone flipped (None: none yet)."""
        expected = previous.values.copy()
        if changed is not None:
            expected[changed] = 1 - expected[changed]
        return (
            self.window == previous.window
            and self.snapshot != previous.snapshot
            and expected == self.values
            and all(
                a.get(key) == b.get(key)
                for a, b in zip(previous.items, self.items, strict=True)
                for key in ("role", "title", "description", "frame", "parent")
            )
        )


def _pair_read(
    window: Window,
    targets: tuple[controls.Control, controls.Control],
    step: tuple[str, JsonObject],
    *,
    acted: bool = False,
) -> _Reading | None:
    name, data = step
    snap = data.get("snapshot")
    if name != _READ or not isinstance(snap, str):
        return None
    items: list[JsonObject] = []
    values: list[int] = []
    for control in targets:
        found = window.element(data, control, acted=acted)
        value = controls.binary(found.get("value")) if found else None
        if not found or value is None:
            return None
        items.append(found)
        values.append(value)
    if items[0]["id"] == items[1]["id"]:
        return None
    return _Reading(snap, items, values, _place(data))


def _pair_waits(
    window: Window,
    targets: tuple[controls.Control, controls.Control],
    changed: int,
    states: tuple[_Reading | None, _Reading | None],
    readings: int,
) -> ModelReply | None:
    """What to do while the last reading still shows the controls as they were before the click."""
    previous, state = states
    if not state or not previous or not state.follows(previous, None):
        return None
    if readings < _READINGS:
        return window.read(again=True)
    return _unchanged(targets[changed], state.items[changed], state.values[changed])


def _pair_action(
    window: Window, target: controls.Pair, tail: list[tuple[str, JsonObject]], readings: int
) -> ModelReply | None:
    """Each verification doubles as a new observation for the next decision."""
    targets = (target.first, target.second)
    if not _pair_read(window, targets, tail[0]):
        return window.leave(tail[0][1])
    return _pair_step(window, targets, tail, readings) or _say(_MISSED)


def _pair_step(
    window: Window,
    targets: tuple[controls.Control, controls.Control],
    tail: list[tuple[str, JsonObject]],
    readings: int,
) -> ModelReply | None:
    seen: set[str] = set()
    previous: _Reading | None = None
    changed = 0
    while tail:
        state = _pair_read(window, targets, tail[0], acted=previous is not None)
        if len(tail) == 1 and (
            waits := _pair_waits(window, targets, changed, (previous, state), readings)
        ):
            return waits
        if (
            not state
            or state.snapshot in seen
            or (previous and not state.follows(previous, changed))
        ):
            break
        seen.add(state.snapshot)
        index = next((i for i, t in enumerate(targets) if state.values[i] != t.desired), None)
        if index is None:
            if len(tail) != 1:
                break
            return _say(
                " ".join(
                    f"{t.spelling(state.items[i])} is {t.word(state.values[i])}."
                    for i, t in enumerate(targets)
                )
            )
        args: JsonObject = dict(
            pid=window.pid,
            window=window.window,
            element=state.items[index]["id"],
            snapshot=state.snapshot,
        )
        if len(tail) == 1:
            return _call(_CLICK, paired=True, **args)
        click, card = tail[1]
        if (
            click != _CLICK
            or card.get("device_id") != window.device
            or card.get("tool") != _CLICK
            or card.get("arguments") != args
        ):
            break
        if len(tail) == 2:
            return window.read()
        previous, changed = state, index
        tail = tail[2:]
    return None


def terminal_notice(reply: ModelReply) -> str:
    """A paused write ends on the call itself, before the normal result and verification."""
    if reply.model == _MODEL and not reply.text and len(reply.tool_calls) == 1:
        call = reply.tool_calls[0]
        if call.name == _SCROLL and call.call_id.startswith(_CALL):
            return _UNCERTAIN_SCROLL
    return ""


def _scrolled(
    window: Window, target: controls.Scroll, tail: list[tuple[str, JsonObject]], readings: int
) -> ModelReply | None:
    before = tail[0][1]
    if not window.in_front(before):
        return _say(_CHANGED)
    if before.get("front_scroll_supported") is not True:
        return _say("Update Atlas on this Mac to scroll by voice.")
    start = voice_scroll.position(before, window.elements(before))
    if not start:
        return None
    down = target.direction == "down"
    if len(tail) == 1:
        if start.value == (1 if down else 0):
            return _say("Already at the bottom." if down else "Already at the top.")
        return _call(
            _SCROLL,
            pid=window.pid,
            window=window.window,
            element=start.track.area,
            snapshot=before["snapshot"],
            direction=target.direction,
            amount=target.amount,
        )
    return _verify_scroll(window, target, start, tail, readings)


def _verify_scroll(
    window: Window,
    target: controls.Scroll,
    start: voice_scroll.Position,
    tail: list[tuple[str, JsonObject]],
    readings: int,
) -> ModelReply:
    before = tail[0][1]
    down = target.direction == "down"
    name, receipt = tail[1]
    if name != _SCROLL or receipt.get("machineId") != window.device or receipt.get("via") != "ax":
        return _say(_UNCERTAIN_SCROLL)
    if len(tail) == 2:
        return window.read(scroll=True)
    name, after = tail[2]
    end = voice_scroll.position(after, window.elements(after, acted=True), area=start.track.area)
    same = (
        len(tail) == 3
        and name == _READ
        and end is not None
        and after.get("front_scroll_supported") is True
        and end.track == start.track
        and _place(before) == _place(after)
        and before["scale"] == after["scale"]
        and before["snapshot"] != after["snapshot"]
    )
    if same and end and end.value == start.value and readings < _READINGS:
        return window.read(scroll=True, again=True)
    verified = same and end and (end.value > start.value if down else end.value < start.value)
    return _say(f"Scrolled {target.direction}." if verified else _UNCERTAIN_SCROLL)


def _advance(
    window: Window,
    target: controls.Request,
    steps: list[tuple[str, JsonObject]],
    grant: mac_app_grants.InRequest | None,
    *,
    permanent: bool,
) -> ModelReply | None:
    if not steps:
        return _call(_LIST)
    if not _origin(window, steps[0]):
        return _say(_CHANGED)
    tail = steps[1:]
    # Losing access cannot undo an action already handed to the Mac.
    action = _SCROLL if isinstance(target, controls.Scroll) else _CLICK
    refusal = _unverified(action) if any(name == action for name, _ in tail) else _DENIED
    if tail and tail[0][0] == _READ and "app_permission" in tail[0][1]:
        if grant != "allowed" or tail[0][1]["app_permission"] != "asked":
            return _say(refusal)
        tail = tail[1:]
    if grant in ("not_allowed", "waiting") or (tail and grant != "allowed" and not permanent):
        return _say(refusal)
    return (
        _continue(window, target, tail)
        if tail
        else window.read(scroll=isinstance(target, controls.Scroll))
    )


def _continue(
    window: Window, target: controls.Request, steps: list[tuple[str, JsonObject]]
) -> ModelReply | None:
    tail, readings = _settling(steps)
    if isinstance(target, controls.Scroll):
        return _scrolled(window, target, tail, readings)
    if isinstance(target, controls.Pair):
        return _pair_action(window, target, tail, readings)
    return _action(window, target, tail, readings)


def _object(raw: object) -> JsonObject | None:
    if not isinstance(raw, str):
        return None
    try:
        data: object = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    return cast(JsonObject, data) if isinstance(data, dict) else None


def _accessibility_denied(data: JsonObject | None) -> bool:
    """Only a structured tool refusal can name a permission. Never quote the device message."""
    return (
        data is not None
        and isinstance(data.get("error"), str)
        and data.get("code") == "accessibility_denied"
    )


def _failed_click(result: JsonObject | None) -> ModelReply | JsonObject:
    if _accessibility_denied(result):
        return _say(_CHECK_FIRST)
    if result and isinstance(result.get("error"), str) and result.get("code") == "access_revoked":
        # The caller knows if another click already ran.
        return result
    return _say("The click wasn’t confirmed.")


def _pending(
    db: sqlite3.Connection, task_id: str, call_id: str, approval_id: object, *, mac: bool
) -> ModelReply | JsonObject:
    """An action card executes its own click. Wait until settled, then only read the state."""
    if not isinstance(approval_id, str):
        return _say(_MISSED)
    row = db.execute(
        "SELECT a.status,a.payload,a.outcome FROM approvals a "
        "JOIN action_reviews r ON r.card_id=a.id "
        "WHERE a.id=? AND r.task_id=? AND a.tool_call_id=? AND a.kind='auto_review.action'",
        (approval_id, task_id, call_id),
    ).fetchone()
    if not row:
        return _say(_MISSED)
    if row[0] in APPROVALS.group("in_play"):
        return _say("Review the click in Atlas. I’ll check the result after approval.")
    payload = _object(row[1])
    if row[0] == "sent":
        return payload if payload is not None else _say(_MISSED)
    if mac and row[0] == "failed" and payload and payload.get("tool") == _CLICK:
        # action_review.execute stores the original tool output as a JSON string in answer.
        outcome = _object(row[2])
        return _failed_click(_object(outcome.get("answer")) if outcome else None)
    return _say("The click wasn’t confirmed.")


def _needs_card(data: JsonObject | None, *, paired: bool) -> bool:
    return data is not None and "error" not in data and (paired or "approval_id" in data)


def _unverified(action: str) -> str:
    return _UNCERTAIN_SCROLL if action == _SCROLL else _MISSED


def _stopped(data: JsonObject | None, action: str, *, acted: bool, previously_acted: bool) -> str:
    """What to say of a call that failed: whether anything may have reached the app."""
    if data is not None and not previously_acted:
        if data.get("category") == "auto_review_failed":
            return _UNCHECKED
        if data.get("code") == "access_revoked":
            return _DENIED
    return _unverified(action) if acted else _UNREAD


def _records(
    db: sqlite3.Connection,
    task_id: str,
    past: list[tuple[str, str, str, str | None]],
    *,
    target: controls.Request,
    mac: bool,
) -> list[tuple[str, JsonObject]] | ModelReply:
    paired = isinstance(target, controls.Pair)
    action = _SCROLL if isinstance(target, controls.Scroll) else _CLICK
    steps: list[tuple[str, JsonObject]] = []
    acted = False
    for call_id, name, status, output in past:
        if (
            not call_id.startswith(_CALL)
            or status != "completed"
            or name not in {_LIST, _READ, action}
            or (name == _CLICK and paired != call_id.startswith(_PAIR_CLICK))
        ):
            return _say(_MISSED)
        data = _object(output)
        previously_acted = acted
        acted = acted or name == action
        if mac and _accessibility_denied(data):
            if acted and action == _SCROLL:
                return _say("The scroll may have gone through. Check the app first. " + _ACCESS)
            return _say(_CHECK_FIRST if acted else _MAC_OFF)
        if name == _CLICK and _needs_card(data, paired=paired):
            card = _pending(db, task_id, call_id, (data or {}).get("approval_id"), mac=mac)
            if isinstance(card, ModelReply):
                return card
            # Use the server's copy of the approved action, never a device claim.
            data = card
        if data is None or "error" in data:
            return _say(_stopped(data, action, acted=acted, previously_acted=previously_acted))
        steps.append((name, data))
    return steps


def _target(run: "RunContext") -> controls.Request | str | None:
    context = run.tool_context
    task = context.run_state.task
    if (
        not task
        or task.trigger != "compose"
        or not context.run.in_compose
        or context.run.subagent
        or run.tool_answers is not None
    ):
        return None
    return (
        controls.scroll(task.instruction)
        or controls.pair(task.instruction)
        or controls.parse(task.instruction)
        or controls.checkbox_hold(task.instruction)
    )


def current_window_only(run: "RunContext") -> bool:
    """A step decided here never sends conversation history to a model."""
    offered = capability_names(run.tools, run.tool_context.catalog.tool_catalog)
    return decide(run, offered) is not None


def used_computer(run: "RunContext") -> bool:
    """Whether this press already called a tool on the user's computer, named or chosen."""
    context = run.tool_context
    task = context.run_state.task
    if task is None or not context.run.in_compose or context.run.subagent:
        return False
    names = sorted(DRIVES_THE_USERS_COMPUTER)
    return bool(
        run.connection.execute(
            f"SELECT 1 FROM task_steps WHERE task_id=? AND name IN ({','.join('?' * len(names))})"
            " LIMIT 1",
            (task.id, *names),
        ).fetchone()
    )


def decide(run: "RunContext", offered: frozenset[str]) -> ModelReply | None:
    task = run.tool_context.run_state.task
    target = _target(run)
    if task is None or target is None:
        return None
    if isinstance(target, str):
        # Only a press that could act is held back from it. Anyone else is just asking.
        devices = run.tool_context.services.devices
        device = devices.compose_device(task.id) if devices else None
        able = device.connectors & {USERS_APPS, USERS_SCREEN_CONTROL} if device else None
        return _say(target) if able else None
    return _for_press(run, offered, task, target)


def _bound(
    run: "RunContext",
    offered: frozenset[str],
    task: tasks.Task,
    target: controls.Request,
    past: list[tuple[str, str, str, str | None]],
) -> tuple[Window, bool] | ModelReply | None:
    """The window this press may work in and whether it is on a Mac, or why the press stops. None:
    nothing began, so the model may answer it."""
    scrolling = isinstance(target, controls.Scroll)
    devices = run.tool_context.services.devices
    identity = devices.compose_window(task.id) if devices else None
    action = _SCROLL if scrolling else _CLICK
    unverified = _unverified(action) if any(row[1] == action for row in past) else None
    if not identity:
        # Missing press metadata must not hand an interrupted plan to a model.
        return _say(unverified or _CHANGED) if past else None
    desktop = compose_control.desktop(run.tool_context)
    if (
        not desktop
        or (scrolling and desktop.platform != "macos")
        or USERS_APPS not in desktop.connectors
        or not {_LIST, _READ, action} <= offered
    ):
        return _say(unverified or _DENIED) if past else None
    window = Window(*identity, desktop.device_id)
    if (
        len(past) > _MOST_STEPS
        or window.app.casefold() in {"atlas", "atlas voice"}
        or window.app.casefold().startswith("atlas voice ")
        or window.bundle.casefold() == "ai.esoteria.atlas"
        or window.bundle.casefold().startswith("ai.esoteria.atlas.")
    ):
        return _say(_MISSED)
    if not target.matches(window.app, window.title):
        return _say(_MISSED) if past else None
    return window, desktop.platform == "macos"


def _for_press(
    run: "RunContext", offered: frozenset[str], task: tasks.Task, target: controls.Request
) -> ModelReply | None:
    db = run.connection
    past = db.execute(
        "SELECT call_id,name,status,output FROM task_steps WHERE task_id=? ORDER BY rowid LIMIT ?",
        (task.id, _MOST_STEPS + 1),
    ).fetchall()
    named = [row for row in past if row[0].startswith(_CALL)]
    if len(named) < len(past) and not any(row[1] in (_CLICK, _SCROLL) for row in named):
        # The model took this press over, and keeps it.
        return None
    bound = _bound(run, offered, task, target, past)
    if bound is None or isinstance(bound, ModelReply):
        return bound
    window, mac = bound
    if db.execute(
        # Newer words on this request. One made on another desktop shares the session.
        "SELECT 1 FROM messages WHERE session_id=? AND task_id=? AND role='user' AND id>? LIMIT 1",
        (task.session_id, task.id, task.message_id),
    ).fetchone():
        return _say(_MISSED)
    steps = _records(db, task.id, past, target=target, mac=mac)
    if isinstance(steps, ModelReply):
        return steps
    grant = mac_app_grants.in_request(db, [task.id], window.bundle)
    return _advance(
        window, target, steps, grant, permanent=mac_app_grants.always_allowed(db, window.bundle)
    )


def stream(run: "RunContext", offered: frozenset[str]) -> AsyncGenerator[StreamPart] | None:
    """This step without a model, or None for the model to take."""
    reply = decide(run, offered)
    return _answer(reply) if reply else None


async def _answer(reply: ModelReply) -> AsyncGenerator[StreamPart]:
    """A direct press uses no language generation. The tool loop still authorizes every call."""
    if reply.text:
        yield TextDelta(reply.text)
    yield reply
