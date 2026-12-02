"""Researching companies in Clay with the rep's research function, which spends the rep's credits:
a list's rows put together by company (each company researched once), Clay's balance, a run of
up to 100 companies started, and its progress and results read
(.scratch/campaign-connectors/issues/09-find-out-what-clays-api-needs.md)."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from atlas.connections.reach import Reach
from atlas.integrations import clay
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_list, json_object
from atlas.store.prospects import ProspectRow

# The most companies one run takes.
PER_RUN = 100


@dataclass(frozen=True)
class Company:
    """One company to research, as Clay is asked about it (`item`: Atlas's id for it in a run),
    and the list's rows at it, which all take its answer."""

    item: str
    name: str
    domain: str
    rows: tuple[int, ...]

    def asked(self, question: str) -> dict[str, Any]:
        """The run's item for this company: the research function's three inputs."""
        inputs = {"company_name": self.name, "company_domain": self.domain, "question": question}
        return {"id": self.item, "inputs": inputs}


@dataclass(frozen=True)
class Researched:
    """What Clay said of one company: its outputs (`answer`, `why`, `source`) when it was
    researched, else Clay's message for why not."""

    item: str
    outputs: dict[str, str] | None
    problem: str = ""


@dataclass(frozen=True)
class RunState:
    """Where a run stands: still running, done with each company's result, or ended in a way
    Atlas doesn't know (`status` as Clay said it)."""

    status: Literal["running", "complete", "other"]
    said: str = ""
    results: tuple[Researched, ...] = ()


@dataclass(frozen=True)
class Balance:
    """The workspace's data credits left, and its actions left when its plan counts them."""

    credits: float
    actions: float | None


def companies(rows: Sequence[ProspectRow]) -> tuple[list[Company], int]:
    """`rows` put together by company, in the order their first row comes: by web address, else
    by name, ignoring case. Also how many rows name no company at all, so can't be researched."""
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
    """The rep's Clay balance (free to read). Raises ProviderError (`not_allowed` for a member
    Clay doesn't show the balance to), httpx errors when Clay doesn't answer."""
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
    """Start the rep's research function on up to PER_RUN companies; Clay's id for the run. It
    spends the rep's credits. Raises ProviderError (Clay refused: nothing ran), httpx errors when
    Clay doesn't answer: then it may have started, so it is never tried again."""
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
    """Where Clay's run `run_id` stands, every page of its results read once it is done.
    Raises ProviderError (also for results that never end: an empty page pointing on, or a
    cursor already followed), httpx errors when Clay doesn't answer."""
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
