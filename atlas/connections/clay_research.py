"""Researching companies in Clay with the user's research function, which spends the user's
credits."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from atlas.connections.reach import Reach
from atlas.integrations import clay
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_list, json_object
from atlas.store.prospects import ProspectRow

PER_RUN = 100


@dataclass(frozen=True)
class Company:
    item: str
    name: str
    domain: str
    rows: tuple[int, ...]

    def asked(self, question: str) -> dict[str, Any]:
        inputs = {"company_name": self.name, "company_domain": self.domain, "question": question}
        return {"id": self.item, "inputs": inputs}


@dataclass(frozen=True)
class Researched:
    item: str
    outputs: dict[str, str] | None
    problem: str = ""


@dataclass(frozen=True)
class RunState:
    status: Literal["running", "complete", "other"]
    said: str = ""
    results: tuple[Researched, ...] = ()


@dataclass(frozen=True)
class Balance:
    credits: float
    actions: float | None


def companies(rows: Sequence[ProspectRow]) -> tuple[list[Company], int]:
    """In the order each company's first row comes, by web address, else by name, ignoring case;
    also how many rows name no company at all."""
    by_key: dict[str, list[ProspectRow]] = {}
    nameless = 0
    for row in rows:
        person = row.prospect
        domain = person.website.strip().lower().removeprefix("www.")
        key = domain or " ".join(person.company.casefold().split())
        if not key:
            nameless += 1
            continue
        by_key.setdefault(key, []).append(row)
    found = [
        Company(
            item=f"c{n}",
            name=next((r.prospect.company for r in at if r.prospect.company), ""),
            domain=next((r.prospect.website for r in at if r.prospect.website), ""),
            rows=tuple(r.row for r in at),
        )
        for n, at in enumerate(by_key.values(), start=1)
    ]
    return found, nameless


async def balance(reach: Reach) -> Balance:
    """Free to read. Raises ProviderError (`not_allowed` for a member Clay doesn't show the
    balance to), or httpx errors when Clay doesn't answer."""
    answer = await reach.clay().request(reach, "GET", "/credits/balance")
    credits, actions = (
        _number(answer.get("balance")),
        _number(answer.get("action_execution_balance")),
    )
    if credits is None:
        raise ProviderError("failed", "Clay didn't say how many credits you have left.")
    return Balance(credits, actions)


async def start_run(
    reach: Reach, function_id: str, question: str, researching: Sequence[Company]
) -> str:
    """Spends the user's credits. Raises ProviderError when Clay refused (nothing ran), or httpx
    errors when Clay doesn't answer: then it may have started, so it is never tried again."""
    if not 1 <= len(researching) <= PER_RUN:
        raise ValueError(f"A Clay run takes 1 to {PER_RUN} companies.")
    body = {"items": [company.asked(question) for company in researching]}
    answer = await reach.clay().request(
        reach, "POST", clay.routine_path(function_id) + "/run", body=body
    )
    run_id = answer.get("routine_run_id")
    if not isinstance(run_id, str) or not run_id:
        raise ProviderError("failed", "Clay didn't say which run it started.")
    return run_id


async def run_state(reach: Reach, run_id: str) -> RunState:
    """Raises ProviderError (also for results that never end: an empty page pointing on, or a
    cursor already followed), or httpx errors when Clay doesn't answer."""
    path = f"/routines/run/{run_id}/results"
    results: list[Researched] = []
    cursor: str | None = None
    seen: set[str] = set()
    while True:
        params: dict[str, Any] = {"limit": PER_RUN, **({"cursor": cursor} if cursor else {})}
        answer = await reach.clay().request(reach, "GET", path, params=params)
        status = answer.get("status")
        if status == "in_progress":
            return RunState("running")
        if status != "complete":
            return RunState("other", said=str(status))
        page = _objects(answer.get("data"))
        results.extend(_researched(item) for item in page)
        following: object = answer.get("cursor")
        if not following:
            return RunState("complete", results=tuple(results))
        if not page or not isinstance(following, str) or following in seen:
            raise ProviderError("failed", "Clay's results for this run never ended; try again.")
        seen.add(following)
        cursor = following


def _researched(item: dict[str, Any]) -> Researched:
    if item.get("status") == "complete":
        result = json_object(item.get("result"))
        outputs = {name: _text(result.get(name)) for name in ("answer", "why", "source")}
        return Researched(str(item.get("id")), outputs)
    message = _text(json_object(item.get("error")).get("message")) or "Clay didn't say why."
    return Researched(str(item.get("id")), None, message)


def _text(value: object) -> str:
    if value is None:
        return ""
    return value.strip() if isinstance(value, str) else str(value)


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _objects(value: object) -> list[dict[str, Any]]:
    return [json_object(item) for item in json_list(value)]
