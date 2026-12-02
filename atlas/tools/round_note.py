"""The `WriteRoundNote` tool: how a round ends, leaving what it went over and anything for the next
round, which opens with it. The apps it names as gone over (among those the round's first message
listed) keep the round's start as their last look by a round; one the message didn't list is left
out with a warning naming it, the note kept. The note kept names the Open items the round
started a Wake-up for, from the starts themselves rather than the model's recall."""

import json
from typing import cast

from atlas.store import last_looked, round_wake_ups, rounds
from atlas.store.db import transaction
from atlas.tools.registry import JsonObject, ToolContext, register, tool_error

SCHEMA: JsonObject = {
    "description": (
        "End this round with a short note for the next round: what you went over and anything "
        "it should know or pick up. The next round opens with it. In apps, name each app you "
        "went over for what's new, by the connection_id and product your first message listed, "
        "so the next round knows when it was last looked at. Not for anything the user should "
        "see (PublishResultCard). This ends the run and returns that the note was kept."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "note": {
                "type": "string",
                "minLength": 1,
                "maxLength": 4000,
                "description": (
                    "Required. What this round went over and what the next should know or pick up."
                ),
            },
            "apps": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "connection_id": {"type": "string"},
                        "product": {"type": "string"},
                    },
                    "required": ["connection_id", "product"],
                    "additionalProperties": False,
                },
                "description": (
                    "Each app this round went over for what's new, by "
                    "its connection_id and product."
                ),
            },
        },
        "required": ["note"],
    },
}


def round_note(args: JsonObject, context: ToolContext) -> str:
    note = args.get("note")
    if not isinstance(note, str) or not note.strip():
        return tool_error("Write what you went over and anything for the next round.")
    found = rounds.of_run(context.database, context.task)
    if found is None or found.task_id is None:
        return tool_error("Only a round leaves a round note.")
    named = _named(args.get("apps") or [])
    kept = [app for app in named if app in found.apps]
    dropped = [app for app in named if app not in found.apps]
    started = round_wake_ups.items_started_by(context.database, found.task_id)
    text = note.strip() + (
        f" It started Wake-ups for Open items {', '.join(started)}." if started else ""
    )
    with transaction(context.database):
        rounds.note(context.database, found.task_id, text, context.clock().timestamp())
        # Since the round began reading: what came in while it read is new to the next round.
        for connection_id, product in dict.fromkeys(kept):
            last_looked.looked(context.database, connection_id, product, "round", found.started_at)
    answer: dict[str, object] = {"noted": True, "wake_ups_started_for": started}
    if dropped:
        left_out = ", ".join(f"{product} ({connection_id})" for connection_id, product in dropped)
        answer["warning"] = (
            f"Left out of the round's apps, not in your first message's list: {left_out}."
        )
    return json.dumps(answer)


def _named(apps: object) -> list[tuple[str, str]]:
    """The (connection_id, product) pairs `apps` names; an entry that isn't one is named by what
    it holds, so it is left out like any app the round didn't list."""
    if not isinstance(apps, list):
        return [("", str(apps))]
    named: list[tuple[str, str]] = []
    for each in cast(list[object], apps):
        if not isinstance(each, dict):
            named.append(("", str(each)))
            continue
        app = cast(dict[str, object], each)
        named.append((str(app.get("connection_id", "")), str(app.get("product", ""))))
    return named


register(
    "WriteRoundNote",
    SCHEMA,
    round_note,
    ends_run=True,
    namespace="atlas",
    step=("note", "what this round went over"),
)
