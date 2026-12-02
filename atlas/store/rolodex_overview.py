"""A Rolodex page's overview: the few short lines the app shows first, under "At a glance", kept
in the page's top block as `overview`
(docs/adr/2026-11-07-a-rolodex-page-leads-with-a-short-overview.md).
Who they are, where things stand (two or three points, each marked whose move it is), the next
step, a short preview of each of the page's sections, the date it was written and the fingerprint
of the page's words it was written from (`of`), so a page whose words changed since shows no
overview until a fresh one is written. One that says nothing (no who, standing, next or
sections) is the writer finding nothing beyond the page's heading: kept so those words aren't
asked about again, and shown as no overview. Its limits are checked with the top block, on every
write, whoever writes it. Pure: no files, no model."""

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, cast

Move = Literal["user", "them", "none"]

MOVES: frozenset[str] = frozenset({"user", "them", "none"})
# The upper limits, in words; the writer is asked for four to five lines in all (fewer for a thin
# page), never the whole story (the user, 2026-11-07).
WHO_WORDS = 40
STANDING_POINTS = 3
STANDING_WORDS = 25
NEXT_WORDS = 20
PREVIEW_WORDS = 12

_FIELDS = frozenset({"who", "standing", "next", "sections", "written", "of"})
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_FINGERPRINT = re.compile(r"[0-9a-f]{12}")


@dataclass(frozen=True)
class Standing:
    move: Move
    text: str


@dataclass(frozen=True)
class Overview:
    who: str
    standing: tuple[Standing, ...]
    next: str | None
    # Each section's preview, by its heading as the page writes it.
    sections: Mapping[str, str]
    written: str
    of: str

    @property
    def says_nothing(self) -> bool:
        """Whether the page said nothing beyond its heading: no who, standing, next or sections."""
        return not (self.who or self.standing or self.next or self.sections)


def fingerprint(words: str) -> str:
    """The fingerprint of a page's words (below its top block, without the Touches section code
    keeps), which an overview names as what it was written from."""
    plain = "\n".join(line.rstrip() for line in words.strip().splitlines())
    return hashlib.sha256(plain.encode("utf-8")).hexdigest()[:12]


def problems(value: object) -> list[str]:
    """Why `value` can't be a page's `overview`, each naming the limit it breaks; none when it
    fits."""
    shape = (
        "overview is {who: <1-2 sentences>, standing: [{move: user|them|none, text}], next: <one"
        " line>?, sections: {<heading>: <preview>}, written: <date>, of: <fingerprint>}"
    )
    if not isinstance(value, dict):
        return [shape]
    fields = cast("dict[str, Any]", value)
    found = [f"overview has no field {key!r} ({shape})" for key in fields if key not in _FIELDS]
    if not _says_nothing(fields):
        found += _text_problems(fields.get("who"), "overview.who", WHO_WORDS, required=True)
    standing = fields.get("standing", [])
    if not isinstance(standing, list):
        found.append("overview.standing is a list of {move: user|them|none, text}")
    else:
        points = cast("list[object]", standing)
        if len(points) > STANDING_POINTS:
            found.append(f"overview.standing has at most {STANDING_POINTS} points")
        for i, point in enumerate(points):
            found += _point_problems(point, f"overview.standing[{i}]")
    found += _text_problems(fields.get("next"), "overview.next", NEXT_WORDS, required=False)
    sections = fields.get("sections", {})
    if not isinstance(sections, dict):
        found.append("overview.sections maps each section's heading to its preview")
    else:
        for heading, preview in cast("dict[object, object]", sections).items():
            found += _text_problems(
                preview, f"overview.sections[{heading!r}]", PREVIEW_WORDS, required=True
            )
    if not _DATE.fullmatch(str(fields.get("written", ""))):
        found.append("overview.written is the date it was written (2026-11-07)")
    if not _FINGERPRINT.fullmatch(str(fields.get("of", ""))):
        found.append("overview.of is the fingerprint of the words it was written from")
    return found


def _says_nothing(fields: Mapping[str, Any]) -> bool:
    return fields.get("who") == "" and not any(
        fields.get(key) for key in ("standing", "next", "sections")
    )


def fitting(previews: Mapping[str, str]) -> dict[str, str]:
    """The section previews within their limit, the rest left out."""
    return {heading: line for heading, line in previews.items() if _within(line, PREVIEW_WORDS)}


def of_top(fields: Mapping[str, Any]) -> Overview | None:
    """The page's overview from its top block; None when it has none (its shape was checked when
    the page was written)."""
    value = fields.get("overview")
    if not isinstance(value, dict):
        return None
    raw = cast("dict[str, Any]", value)
    if problems(raw):
        return None
    standing = tuple(
        Standing(cast("Move", point["move"]), str(point["text"]).strip())
        for point in cast("list[dict[str, Any]]", raw.get("standing") or [])
    )
    next_step = raw.get("next")
    return Overview(
        who=str(raw["who"]).strip(),
        standing=standing,
        next=str(next_step).strip() if isinstance(next_step, str) and next_step.strip() else None,
        sections={
            str(heading): str(preview).strip()
            for heading, preview in cast("dict[object, object]", raw.get("sections") or {}).items()
        },
        written=str(raw["written"]),
        of=str(raw["of"]),
    )


def as_field(overview: Overview) -> dict[str, Any]:
    """The overview as its top block field holds it."""
    field: dict[str, Any] = {
        "who": overview.who,
        "standing": [{"move": point.move, "text": point.text} for point in overview.standing],
    }
    if overview.next:
        field["next"] = overview.next
    field["sections"] = dict(overview.sections)
    field["written"] = overview.written
    field["of"] = overview.of
    return field


def _point_problems(point: object, where: str) -> list[str]:
    if not isinstance(point, dict):
        return [f"{where} is {{move: user|them|none, text}}"]
    fields = cast("dict[str, Any]", point)
    found: list[str] = []
    if fields.get("move") not in MOVES or set(fields) - {"move", "text"}:
        found.append(f"{where} is {{move: user|them|none, text}}")
    return found + _text_problems(
        fields.get("text"), f"{where}.text", STANDING_WORDS, required=True
    )


def _text_problems(value: object, where: str, most: int, *, required: bool) -> list[str]:
    if value is None and not required:
        return []
    if not isinstance(value, str) or not value.strip():
        return [f"{where} is required"] if required else [f"{where} is words, when there are any"]
    if not _within(value, most):
        return [f"{where} is at most {most} words (it has {len(value.split())})"]
    return []


def _within(words: str, most: int) -> bool:
    return len(words.split()) <= most
