"""`SetCanvasData`: one routine slot a Canvas declares, filled in place, as Grok Bot's
SetPageData fills a Page's (.scratch/live-pages/issues/02): the Canvas keeps its module and
version, and the blocks reading the slot redraw with the value. A value keeps the slot's
snapshot's shape and is at most 64 KB; anything else is refused with nothing written
(docs/adr/2026-11-02-live-canvas-sources-only-read.md)."""

import json
from typing import cast

from atlas.store import canvas_values, canvases
from atlas.tools import canvas_sources
from atlas.tools.arguments import text
from atlas.tools.canvas_sources import Json
from atlas.tools.registry import Effects, JsonObject, ToolContext, register, tool_error


async def set_data(args: JsonObject, context: ToolContext) -> str:
    found = canvases.find(context.database, text(args, "canvas_id") or "")
    if found is None or found.current is None:
        return tool_error("No Canvas has this canvas_id. List them with canvas_list.")
    source_id = text(args, "source_id") or ""
    try:
        declared = canvas_sources.declared(found.current.source)
    except canvas_sources.Refused as refused:
        return tool_error(f"This Canvas's sources block is broken: {refused}")
    slot = next((each for each in declared if each.id == source_id), None)
    if slot is None or slot.kind != "routine":
        slots = ", ".join(each.id for each in declared if each.kind == "routine") or "none"
        return tool_error(
            f'This Canvas declares no routine slot "{source_id}"; its slots: {slots}. Add one '
            "to its sources block with canvas_edit to fill it."
        )
    if "value" not in args:
        return tool_error("Give the slot's new value in value.")
    value = cast(Json, args["value"])
    if canvas_sources.size(value) > canvas_sources.MOST_VALUE_BYTES:
        return tool_error("The value is over 64 KB; keep only what the Canvas draws.")
    if not canvas_sources.same_shape(value, slot.snapshot):
        return tool_error(
            f"The value doesn't keep the shape of \"{source_id}\"'s snapshot: the same JSON kind,"
            " and every key the snapshot has with the same kind of value.",
            snapshot=slot.snapshot,
        )
    canvas_values.put(
        context.database,
        found.id,
        source_id,
        value,
        context.clock().timestamp(),
        canvas_sources.declaration(slot),
    )
    context.database.commit()
    return json.dumps(
        {
            "canvas_id": found.id,
            "source_id": source_id,
            "message": f"Set {source_id} on {found.title}; it shows the next time it is read.",
        },
        ensure_ascii=False,
    )


register(
    "SetCanvasData",
    {
        "description": (
            "Fill one routine slot on a Canvas with a new value, in place: the Canvas keeps its "
            "content, layout and version, and the blocks that read the slot redraw. A slot is a "
            'source the Canvas declares with kind "routine" in its atlas-canvas-sources block; its '
            "snapshot is the shape every value must keep. Use it when a routine, or the person, "
            "wants the figures on an existing Canvas brought up to date and nothing about its "
            "words or structure changes; use EditCanvas instead to change the Canvas itself. "
            "Returns the Canvas and slot ids. A "
            "slot the Canvas doesn't declare, a value of another shape, or one over 64 KB is "
            "refused with the reason, and nothing is written."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "canvas_id": {"type": "string", "description": "The Canvas, from ListCanvases."},
                "source_id": {"type": "string", "description": "The routine slot's id."},
                "value": {"description": "The new value, in the slot's snapshot's shape."},
            },
            "required": ["canvas_id", "source_id", "value"],
        },
    },
    set_data,
    namespace="atlas",
    step=("update", "data in a Canvas"),
    effects=Effects(acts=True, made_or_sent=True),
)
