"""`ReadUiMap`, Grok Bot's UiMap in Atlas: a surface of the desktop app's map (`atlas/ui_map.json`,
held to the renderer by tests/skills/test_ui_map.py) or one row of it, so Atlas answers "where is
X" with the real path and a link that opens it. The `atlas-app-map` skill lists the surfaces."""

import json
from difflib import SequenceMatcher
from functools import cache
from typing import Any, cast

from atlas import paths
from atlas.tools.arguments import text
from atlas.tools.registry import JsonObject, ToolContext, register, tool_error

# Below this likeness an item matches no row, and the whole surface answers instead.
_CLOSE_ENOUGH = 0.45


@cache
def _surfaces() -> dict[str, JsonObject]:
    loaded = cast(JsonObject, json.loads(paths.ui_map_file().read_text()))
    return {surface["id"]: surface for surface in cast(list[JsonObject], loaded["surfaces"])}


# What a row holds only for its check against the renderer (tests/skills/test_ui_map.py).
_CHECKED_ONLY = frozenset({"source", "anchor_source", "inside_an_item", "is_the_page"})


def _shown(row: JsonObject) -> JsonObject:
    """A row as the model reads it: everything but what it was checked against."""
    return {key: value for key, value in row.items() if key not in _CHECKED_ONLY}


def _likeness(item: str, row: JsonObject) -> float:
    wanted = item.casefold()
    return max(
        SequenceMatcher(None, wanted, str(row[key]).casefold()).ratio()
        for key in ("anchor", "label")
    )


def ui_map(args: JsonObject, context: ToolContext) -> str:
    surfaces = _surfaces()
    surface = surfaces.get(text(args, "surface") or "")
    if surface is None:
        return tool_error("No such surface. Use one of these ids.", surfaces=sorted(surfaces))
    rows = cast(list[JsonObject], surface["rows"])
    found: dict[str, Any] = {"surface": surface["id"], "title": surface["title"]}
    item = text(args, "item")
    if item is None:
        return json.dumps(
            {**found, "about": surface["about"], "rows": [_shown(row) for row in rows]},
            ensure_ascii=False,
        )
    wanted = item.casefold().strip()
    exact = [row for row in rows if wanted in (row["anchor"], str(row["label"]).casefold())]
    if exact:
        return json.dumps({**found, "row": _shown(exact[0])}, ensure_ascii=False)
    best = max(rows, key=lambda row: _likeness(wanted, row))
    if _likeness(wanted, best) >= _CLOSE_ENOUGH:
        return json.dumps({**found, "row": _shown(best), "closest": True}, ensure_ascii=False)
    return json.dumps(
        {
            **found,
            "message": f"The map has no row like {item!r}; here is the whole surface.",
            "rows": [_shown(row) for row in rows],
        },
        ensure_ascii=False,
    )


register(
    "ReadUiMap",
    {
        "description": (
            "Look up the Atlas desktop app's map: the real places and paths in its main window, "
            "so you can tell the user exactly where something is. The atlas-app-map skill lists "
            "the surfaces. {surface} returns that surface's rows: each row's label, path (the "
            "clicks "
            "that reach it), what it does, its controls, any confirm step, and a link. "
            "{surface, item} gives one row, by its anchor or label. An unknown surface answers "
            "with the valid ids, so retry with one of them rather than guessing a path; an "
            "unknown item answers with the closest row, marked closest, or the whole surface. "
            "Give the user the path in words, and the link as a markdown link such as "
            "[Settings › Vault › Add a login](#atlas/settings/vault/add-login): in the app it "
            "opens that page or Settings section at the row and marks it. Never invent a path "
            "the map doesn't have. Not for controlling the app."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "surface": {
                    "type": "string",
                    "description": "A surface id from the atlas-app-map skill, such as sidebar, "
                    "connectors or settings/vault.",
                },
                "item": {
                    "type": "string",
                    "description": "One row of that surface, by its anchor (morning-brief) or its "
                    "label. Leave it out for the whole surface.",
                },
            },
            "required": ["surface"],
        },
    },
    ui_map,
    namespace="atlas",
    step=("look", "up a place in Atlas"),
)
