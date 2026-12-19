"""`ReadUiMap`: a surface of the desktop app's map (`atlas/ui_map.json`, held to the renderer by
tests/skills/test_ui_map.py) or one row of it, so Atlas answers "where is X" with the real path and
a link that opens it."""

import json
from difflib import SequenceMatcher
from functools import cache
from typing import Any, cast

from pydantic import BaseModel, Field

from atlas import config, paths
from atlas.tools.arguments import text
from atlas.tools.registry import (
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)

_CLOSE_ENOUGH = 0.45


@cache
def _mapped() -> list[JsonObject]:
    loaded = cast(JsonObject, json.loads(paths.ui_map_file().read_text(encoding="utf-8")))
    return cast(list[JsonObject], loaded["surfaces"])


def _surfaces() -> dict[str, JsonObject]:
    self_hosted = config.capabilities().self_hosted_copy
    return {
        surface["id"]: surface
        for surface in _mapped()
        if not (self_hosted and surface.get("hosted_only"))
        and not (not self_hosted and surface.get("self_hosted_only"))
    }


_CHECKED_ONLY = frozenset(
    {
        "source",
        "anchor_source",
        "inside_an_item",
        "is_the_page",
        "hosted_only",
        "self_hosted_only",
        "self_hosted_about",
        "self_hosted_label",
        "self_hosted_path",
    }
)


def _said(entry: JsonObject, key: str) -> str:
    if config.capabilities().self_hosted_copy and f"self_hosted_{key}" in entry:
        return str(entry[f"self_hosted_{key}"])
    return str(entry[key])


def _about(entry: JsonObject) -> str:
    return _said(entry, "about")


def _rows(surface: JsonObject) -> list[JsonObject]:
    self_hosted = config.capabilities().self_hosted_copy
    rows = cast(list[JsonObject], surface["rows"])
    return [
        _shown(row)
        for row in rows
        if not (self_hosted and row.get("hosted_only"))
        and not (not self_hosted and row.get("self_hosted_only"))
    ]


def _shown(row: JsonObject) -> JsonObject:
    shown = {key: value for key, value in row.items() if key not in _CHECKED_ONLY}
    said = {key: _said(row, key) for key in ("label", "path", "about") if key in row}
    return {**shown, **said}


def _likeness(item: str, row: JsonObject) -> float:
    wanted = item.casefold()
    return max(
        SequenceMatcher(None, wanted, str(row[key]).casefold()).ratio()
        for key in ("anchor", "label")
    )


def visible_surfaces() -> dict[str, JsonObject]:
    """Desktop app surfaces visible to this profile (hosted vs. self-hosted)."""
    return _surfaces()


def visible_rows(surface: JsonObject) -> list[JsonObject]:
    """Rows of `surface` visible to this profile, with profile-specific labels and paths."""
    return _rows(surface)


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
            {**found, "about": _about(surface), "rows": rows},
            ensure_ascii=False,
        )
    wanted = item.casefold().strip()
    exact = [row for row in rows if wanted in (row["anchor"], str(row["label"]).casefold())]
    if exact:
        return json.dumps({**found, "row": exact[0]}, ensure_ascii=False)
    best = max(rows, key=lambda row: _likeness(wanted, row))
    if _likeness(wanted, best) >= _CLOSE_ENOUGH:
        return json.dumps({**found, "row": best, "closest": True}, ensure_ascii=False)
    return json.dumps(
        {
            **found,
            "message": f"The map has no row like {item!r}; here is the whole surface.",
            "rows": rows,
        },
        ensure_ascii=False,
    )


class ReadUiMapParams(BaseModel):
    surface: str = Field(
        description="A surface id from the atlas-app-map skill, such as sidebar, "
        "connectors or settings/vault."
    )
    item: str | None = Field(
        default=None,
        description="One row of that surface, by its anchor (morning-brief) or its "
        "label. Leave it out for the whole surface.",
    )


register(
    "ReadUiMap",
    schema_from_model(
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
        "the map doesn't have. Not for controlling the app.",
        ReadUiMapParams,
    ),
    ui_map,
    namespace="atlas",
    step=("look", "up a place in Atlas"),
)
