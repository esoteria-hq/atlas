"""How a cost card's work ended, and credits as the user reads them."""

from dataclasses import dataclass
from typing import Literal

from atlas.store.approvals import JsonObject


@dataclass(frozen=True)
class Spent:
    status: Literal["sent", "failed", "unknown"]
    outcome: JsonObject
    problem: str | None = None


def credits(amount: float) -> str:
    return f"{amount:,.0f}" if amount == int(amount) else f"{amount:,.1f}"


def left_out_since(count: int) -> str:
    return f"{people(count)} you left out since {'was' if count == 1 else 'were'} dropped"


def people(count: int, unit: str = "people") -> str:
    one = {"people": "person", "companies": "company"}.get(unit, unit)
    return f"1 {one}" if count == 1 else f"{count:,} {unit}"


def dropped_first(count: int) -> str:
    who = "1 person" if count == 1 else f"{count:,} people"
    was = "was" if count == 1 else "were"
    return f"{who} on the list the user left out {was} dropped from it first."
