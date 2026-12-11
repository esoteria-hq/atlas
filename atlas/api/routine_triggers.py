"""A routine's trigger from the flat fields the model writes (a schedule, a one-off time, an app
event, GitHub's events, the pages and feeds a schedule watches), for the sentence reader and
`UpdateRoutine`."""

from typing import Any, cast

from pydantic import TypeAdapter, ValidationError

from atlas.api.contracts.routines import RoutineReadResult, RoutineTrigger
from atlas.proactive.schedules import clock_zone, next_run
from atlas.store.sessions import JsonObject

TRIGGER: TypeAdapter[RoutineTrigger] = TypeAdapter(RoutineTrigger)


def starts_on(trigger: RoutineTrigger) -> bool:
    """Whether a new routine with this trigger starts switched on: a custom webhook's waits off
    until a signed test of its secret arrives (`routine_readiness.check_custom_webhooks`), and
    every other starts on."""
    return not (trigger.kind == "event" and trigger.source == "custom.webhook")


def from_written(written: JsonObject) -> RoutineTrigger | None:
    """The trigger the flat fields name, their times already moments (`routines.at_its_moment`):
    a cron `schedule` (with `timezone`, the `watches`, `watch_pages` or `watch_web` it reads and
    its `research_poll_seconds`), else an `event` (source, connection_id, resource, event_kinds),
    else `github` events (repo, events and its filters), else a one-off `at`; None when they name
    none. ValueError for fields that can't be one."""
    schedule, event, at = written.get("schedule"), written.get("event"), written.get("at")
    github = written.get("github")
    if isinstance(schedule, str) and schedule:
        pages = cast(list[object], written.get("watch_pages") or [])
        web = written.get("watch_web")
        watches = [
            *cast(list[object], written.get("watches") or []),
            *({"kind": "page", "url": page} for page in pages),
            *([{**cast(dict[str, Any], web), "kind": "web"}] if isinstance(web, dict) else []),
        ]
        trigger: dict[str, Any] = {
            "kind": "schedule",
            "cron": schedule,
            "timezone": written.get("timezone"),
            "watches": watches,
        }
        if isinstance(written.get("research_poll_seconds"), int):
            trigger["research_poll_seconds"] = written["research_poll_seconds"]
        if "check_script" in written:
            trigger["check_script"] = written["check_script"]
        return TRIGGER.validate_python(trigger)
    if isinstance(event, dict):
        return TRIGGER.validate_python({**cast(dict[str, Any], event), "kind": "event"})
    if isinstance(github, dict):
        try:
            return TRIGGER.validate_python({**cast(dict[str, Any], github), "kind": "github"})
        except ValidationError as error:
            said = [each["msg"].removeprefix("Value error, ") for each in error.errors()]
            raise ValueError("The github trigger: " + " ".join(said)) from None
    if isinstance(at, (int, float)):
        return TRIGGER.validate_python(
            {"kind": "once", "at": at, "timezone": written.get("timezone")}
        )
    return None


def read_trigger(reading: JsonObject, now: float) -> RoutineReadResult:
    """The sentence reader's reading as a draft routine; ValueError for a schedule with no run."""
    trigger = from_written(reading)
    if trigger is not None and trigger.kind == "schedule":
        next_run(trigger.cron, clock_zone(trigger.timezone), now)
    return RoutineReadResult(
        name=str(reading.get("name") or ""),
        description=str(reading.get("description") or ""),
        task=str(reading.get("task") or ""),
        trigger=trigger,
        schedule_said=cast(str | None, reading.get("schedule_said")),
        ends_at=cast(float | None, reading.get("ends_at")),
        problem=cast(str | None, reading.get("problem")),
    )


def updated_trigger(written: JsonObject, previous: RoutineTrigger) -> RoutineTrigger | None:
    """Merge an edit into its saved trigger, preserving unnamed fields of the same kind. A new
    kind starts fresh; None means the edit names no trigger fields."""
    fields = {
        "schedule",
        "at",
        "event",
        "github",
        "timezone",
        "watches",
        "watch_pages",
        "watch_web",
        "research_poll_seconds",
        "check_script",
    }
    if not fields.intersection(written):
        return None
    selected = previous.kind
    for field, kind in (
        ("schedule", "schedule"),
        ("event", "event"),
        ("github", "github"),
        ("at", "once"),
    ):
        if written.get(field) is not None:
            selected = kind
            break
    if selected != previous.kind:
        return from_written(written)
    saved = previous.model_dump(mode="json", exclude={"kind"})
    if previous.kind == "schedule":
        saved["schedule"] = saved.pop("cron")
        if "watch_pages" in written or "watch_web" in written:
            saved.pop("watches", None)
    elif previous.kind == "event":
        event = written.get("event")
        return from_written(
            {"event": {**saved, **(cast(dict[str, Any], event) if isinstance(event, dict) else {})}}
        )
    elif previous.kind == "github":
        github = written.get("github")
        changed = cast(dict[str, Any], github) if isinstance(github, dict) else {}
        return from_written({"github": {**saved, **changed}})
    return from_written({**saved, **written})
