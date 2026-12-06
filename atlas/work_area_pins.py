"""The starts the user pinned on each area page, in the order pinned, four an area at most: kept as
config.yaml's one `work_areas:` line (`{"sales": {"pinned": ["cold-outreach"]}}`), so they are
the profile's and follow the user to any Mac. A line edited by hand keeps only what its area
has."""

import json
from typing import cast, get_args

from atlas import config
from atlas.work_areas import STARTERS, WorkArea

MOST_PINS = 4

_SETTING = "work_areas"
_AREAS: tuple[WorkArea, ...] = get_args(WorkArea.__value__)


class PinRefused(ValueError):
    """A pin Atlas didn't keep, with why in the page's words."""


def _of(area: WorkArea) -> list[str]:
    return [starter["id"] for starter in STARTERS if starter["area"] == area]


def _every() -> dict[WorkArea, list[str]]:
    given = config.setting(_SETTING)
    held = cast(dict[str, object], given) if isinstance(given, dict) else {}
    kept: dict[WorkArea, list[str]] = {}
    for area in _AREAS:
        part = held.get(area)
        pins = cast(dict[str, object], part).get("pinned") if isinstance(part, dict) else None
        if not isinstance(pins, list):
            continue
        offered = _of(area)
        named = (one for one in cast(list[object], pins) if isinstance(one, str))
        mine = list(dict.fromkeys(one for one in named if one in offered))[:MOST_PINS]
        if mine:
            kept[area] = mine
    return kept


def _save(every: dict[WorkArea, list[str]]) -> None:
    config.save_line(
        _SETTING, json.dumps({area: {"pinned": pins} for area, pins in every.items() if pins})
    )


def pinned(area: WorkArea) -> list[str]:
    """`area`'s pinned starts, in the order pinned."""
    return _every().get(area, [])


def pin(area: WorkArea, start_id: str) -> None:
    """Pin `start_id` on `area`; one already pinned stays where it is. PinRefused for a start the
    area doesn't offer, or a fifth pin, and nothing changes."""
    if start_id not in _of(area):
        raise PinRefused("That start isn't one this area offers.")
    every = _every()
    mine = every.get(area, [])
    if start_id in mine:
        return
    if len(mine) >= MOST_PINS:
        raise PinRefused("Four starts are pinned here already. Unpin one first.")
    _save({**every, area: [*mine, start_id]})


def unpin(area: WorkArea, start_id: str) -> None:
    """Unpin `start_id` from `area`; one not pinned changes nothing."""
    every = _every()
    mine = every.get(area, [])
    if start_id in mine:
        _save({**every, area: [one for one in mine if one != start_id]})
