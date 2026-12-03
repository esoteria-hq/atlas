"""`ReadUiMap`: a surface of the desktop app's map (`atlas/ui_map.json`,
held to the renderer by tests/skills/test_ui_map.py) or one row of it, so Atlas answers "where is
X" with the real path and a link that opens it. The `atlas-app-map` skill lists the surfaces."""

import json
from difflib import SequenceMatcher
from functools import cache
from typing import Any, cast

from atlas import config, paths
from atlas.tools.arguments import text
from atlas.tools.registry import JsonObject, ToolContext, register, tool_error

# Below this likeness an item matches no row, and the whole surface answers instead.
_CLOSE_ENOUGH = 0.45


@cache
def _mapped() -> list[JsonObject]:
    loaded = cast(JsonObject, json.loads(paths.ui_map_file().read_text()))
    return cast(list[JsonObject], loaded["surfaces"])


def _surfaces() -> dict[str, JsonObject]:
    """The surfaces this Atlas's app draws: a self-hosted one has no Billing or Invite, and no
    row `hosted_only` marks (signing out, deleting the account)."""
    self_hosted = config.self_hosted()
    return {
        surface["id"]: surface
        for surface in _mapped()
        if not (self_hosted and surface.get("hosted_only"))
    }


# What a row holds only for its check against the renderer (tests/skills/test_ui_map.py), and
# what says whether this Atlas shows it and in what words.
_CHECKED_ONLY = frozenset(
    {
        "source",
        "anchor_source",
        "inside_an_item",
        "is_the_page",
        "hosted_only",
        "self_hosted_about",
    }
)


def _about(entry: JsonObject) -> str:
    """A surface's or row's about as this Atlas shows it: a self-hosted one's own words where
    the map gives them."""
    if config.self_hosted() and "self_hosted_about" in entry:
        return str(entry["self_hosted_about"])
    return str(entry["about"])


def _rows(surface: JsonObject) -> list[JsonObject]:
    """The surface's rows this Atlas's app draws."""
    rows = cast(list[JsonObject], surface["rows"])
    return [row for row in rows if not (config.self_hosted() and row.get("hosted_only"))]


def _shown(row: JsonObject) -> JsonObject:
    """A row as the model reads it: everything but what it was checked against, in this Atlas's
    words."""
    shown = {key: value for key, value in row.items() if key not in _CHECKED_ONLY}
    return {**shown, "about": _about(row)} if "about" in row else shown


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
    rows = _rows(surface)
    found: dict[str, Any] = {"surface": surface["id"], "title": surface["title"]}
    item = text(args, "item")
    if item is None:
        return json.dumps(
            {**found, "about": _about(surface), "rows": [_shown(row) for row in rows]},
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
