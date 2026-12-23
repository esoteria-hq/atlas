"""A scroll is observable only on the same visible vertical track in two fresh app reads."""

import math
from dataclasses import dataclass
from typing import TypeGuard, cast

from atlas.store.sessions import JsonObject


@dataclass(frozen=True)
class _Rect:
    x: int
    y: int
    width: int
    height: int

    def includes(self, child: "_Rect", *, rounding: int = 0) -> bool:
        return (
            self.x - rounding <= child.x
            and self.y - rounding <= child.y
            and child.x + child.width <= self.x + self.width + rounding
            and child.y + child.height <= self.y + self.height + rounding
        )


def _rect(element: JsonObject) -> _Rect | None:
    frame = cast(JsonObject | None, element.get("frame"))
    if not isinstance(frame, dict):
        return None
    fields = ("x", "y", "width", "height")
    if any(type(frame.get(key)) is not int for key in fields):
        return None
    rect = _Rect(*(frame[key] for key in fields))
    return rect if rect.width > 0 and rect.height > 0 else None


def _positive(number: object) -> TypeGuard[float]:
    return (
        isinstance(number, (int, float)) and not isinstance(number, bool) and 0 < number < math.inf
    )


def _visible(output: JsonObject, rect: _Rect) -> bool:
    window = cast(JsonObject, output["window"])
    scale = output.get("scale")
    width, height = window.get("width"), window.get("height")
    return (
        _positive(scale)
        and _positive(width)
        and _positive(height)
        and math.isfinite(width * scale)
        and math.isfinite(height * scale)
        and _Rect(0, 0, 1280, 800).includes(rect)
        and rect.x + rect.width <= math.ceil(width * scale)
        and rect.y + rect.height <= math.ceil(height * scale)
    )


@dataclass(frozen=True)
class _Rail:
    bar: int
    frame: _Rect
    value: float


@dataclass(frozen=True)
class Track:
    area: int
    parent: int | None
    frame: _Rect
    bar: int
    rail: _Rect
    # A vertical gesture must leave the other axis on the same track at the same position.
    horizontal: _Rail | None = None


@dataclass(frozen=True)
class Position:
    track: Track
    value: float


def _rail(bar: JsonObject, area: int, bounds: _Rect) -> _Rail | None:
    frame = _rect(bar)
    value = bar.get("value")
    if (
        bar.get("parent") != area
        or not frame
        # The Mac rounds the area and its children independently to whole canvas pixels.
        or not bounds.includes(frame, rounding=1)
        or frame.height == frame.width
        or not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not 0 <= value <= 1
    ):
        return None
    return _Rail(bar["id"], frame, value)


def _axes(bars: list[JsonObject], area: int, frame: _Rect) -> tuple[_Rail, _Rail | None] | None:
    vertical = horizontal = None
    for bar in bars:
        rail = _rail(bar, area, frame)
        if not rail:
            return None
        if rail.frame.height > rail.frame.width:
            if vertical or bar.get("enabled") is not True or bar.get("settable") is not True:
                return None
            vertical = rail
        else:
            if horizontal:
                return None
            horizontal = rail
    if not vertical:
        return None
    return vertical, horizontal


def position(output: JsonObject, elements: list[JsonObject] | None) -> Position | None:
    if not elements:
        return None
    areas = [e for e in elements if e.get("role") == "AXScrollArea"]
    bars = [e for e in elements if e.get("role") == "AXScrollBar"]
    if len(areas) != 1 or len(bars) not in (1, 2):
        return None
    area = areas[0]
    for element in (area, *bars):
        key = element.get("id")
        if type(key) is not int or key < 0 or sum(e.get("id") == key for e in elements) != 1:
            return None
    frame = _rect(area)
    if area.get("enabled") is False or not frame or not _visible(output, frame):
        return None
    rails = _axes(bars, area["id"], frame)
    if not rails:
        return None
    vertical, horizontal = rails
    track = Track(area["id"], area.get("parent"), frame, vertical.bar, vertical.frame, horizontal)
    return Position(track, vertical.value)
