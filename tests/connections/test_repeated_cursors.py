"""Paging a provider's list ends: a page that hands back a cursor already followed, or an empty page
that still points on, is refused as an incomplete answer instead of read forever."""

from typing import Any, cast

import pytest

from atlas.connections import clay_research, instantly_reads
from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError

pytestmark = pytest.mark.anyio


class _Api:
    """A provider API answering every request with the next of `pages`, the last again after."""

    def __init__(self, pages: list[dict[str, Any]]) -> None:
        self.pages, self.asked = pages, 0

    async def request(self, _reach: Any, _method: str, _path: str, **_: Any) -> dict[str, Any]:
        self.asked += 1
        if self.asked > 50:
            raise AssertionError("Paged on past any real list.")
        return self.pages[min(self.asked, len(self.pages)) - 1]


class _Reach:
    def __init__(self, api: _Api) -> None:
        self.api = api

    def clay(self) -> _Api:
        return self.api

    def instantly(self) -> _Api:
        return self.api


def _clay_page(cursor: str | None, items: int = 1) -> dict[str, Any]:
    data: list[dict[str, Any]] = [
        {"id": f"co_{n}", "status": "complete", "result": {}} for n in range(items)
    ]
    return {"status": "complete", "data": data, "cursor": cursor}


@pytest.mark.parametrize(
    "pages",
    [
        [_clay_page("a"), _clay_page("a")],
        [_clay_page("a"), _clay_page("b"), _clay_page("a")],
        [_clay_page("a"), _clay_page("b", items=0)],
    ],
    ids=["repeated", "cycle", "empty"],
)
async def test_a_clay_runs_results_that_never_end_are_refused(pages: list[dict[str, Any]]) -> None:
    api = _Api(pages)

    with pytest.raises(ProviderError):
        await clay_research.run_state(cast(Reach, _Reach(api)), "run_1")


async def test_a_clay_runs_results_are_read_to_their_last_page() -> None:
    api = _Api([_clay_page("a"), _clay_page(None)])

    state = await clay_research.run_state(cast(Reach, _Reach(api)), "run_1")

    assert state.status == "complete" and len(state.results) == 2


def _campaigns_page(cursor: str | None, items: int = 1) -> dict[str, Any]:
    return {"items": [{"id": f"c{n}"} for n in range(items)], "next_starting_after": cursor}


@pytest.mark.parametrize(
    "pages",
    [
        [_campaigns_page("a", items=0)],
        [_campaigns_page("a"), _campaigns_page("a")],
    ],
    ids=["empty", "repeated"],
)
async def test_instantly_campaign_pages_that_never_end_are_refused(
    pages: list[dict[str, Any]],
) -> None:
    api = _Api(pages)

    with pytest.raises(ProviderError):
        await instantly_reads.campaigns(cast(Reach, _Reach(api)), most=1000)
