"""The steps the `build_*_catalogue.py` scripts share: downloading an API's description, reading
its schemas, cutting its words short, describing a parameter or a body field the way every
catalogue does, and checking and writing the catalogue Atlas ships."""

import json
import re
import urllib.request
from collections.abc import Iterable
from pathlib import Path
from typing import Any, cast

type Json = dict[str, Any]

CATALOGUES = Path(__file__).resolve().parents[1] / "atlas" / "integrations" / "catalogues"


def fetched(url: str, *, timeout: float | None = None) -> bytes:
    """`url`'s body, asked for as `atlas-catalogue-builder`: some hosts (Instantly's) refuse
    Python's own user agent. Without `timeout`, urlopen's own default applies."""
    request = urllib.request.Request(url, headers={"User-Agent": "atlas-catalogue-builder"})
    if timeout is None:
        with urllib.request.urlopen(request) as response:
            return response.read()
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def fetched_json(url: str) -> Json:
    return cast(Json, json.loads(fetched(url)))


def resolved(schema: Json, schemas: Json) -> Json:
    """`schema`, its `$ref` followed and an `allOf`'s properties gathered into one."""
    if "$ref" in schema:
        return resolved(cast(Json, schemas[str(schema["$ref"]).rsplit("/", 1)[-1]]), schemas)
    if "allOf" in schema:
        merged: Json = {"type": "object", "properties": {}}
        for part in cast(list[Json], schema["allOf"]):
            merged["properties"] |= resolved(part, schemas).get("properties") or {}
        return merged
    return schema


def schema_type(schema: Json) -> str:
    """A schema's JSON type; the first of a `oneOf`'s, else string."""
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((k for k in cast(list[str], kind) if k != "null"), None)
    if not kind and schema.get("oneOf"):
        return schema_type(cast(Json, schema["oneOf"][0]))
    return str(kind or "string")


def short(text: str, limit: int) -> str:
    """`text` on one line, cut to `limit` characters with an ellipsis."""
    flat = re.sub(r"\s+", " ", str(text)).strip()
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


def about_text(summary: str, description: str, *, skip: tuple[str, ...], limit: int) -> str:
    """The summary, then the description's first paragraph that doesn't start with one of
    `skip` (a table, a heading, a note on scopes), cut to `limit`."""
    for paragraph in str(description).split("\n\n"):
        flat = paragraph.strip()
        if flat and not flat.startswith(skip):
            return short(f"{summary}. {flat}", limit)
    return short(summary, limit)


def parameter(where: str, kind: str, about: str, *, required: bool = False) -> Json:
    """A path or query parameter as a catalogue holds it."""
    return {"in": where, "type": kind, **({"required": True} if required else {}), "about": about}


def field(kind: str, about: str) -> str:
    """A body field as a catalogue holds it: "type: what it is", or the type alone."""
    return f"{kind}: {about}" if about else kind


def check_unique_ids(operations: Iterable[Json]) -> None:
    ids = [entry["id"] for entry in operations]
    if len(set(ids)) != len(ids):
        raise SystemExit(f"two methods share an id: {sorted({i for i in ids if ids.count(i) > 1})}")


def write_catalogue(out: Path, catalogue: Json) -> None:
    """Write `catalogue` compactly, one line, as Atlas reads it and the repo commits it."""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(catalogue, ensure_ascii=False, separators=(",", ":")) + "\n")
