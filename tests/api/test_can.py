"""An area's starts as the engine serves them (`can.list`), each with when it came to Atlas, when
the user last started a chat with it and whether they pinned it; pins kept in the profile's
config.yaml (`can.pin`, `can.unpin`), four an area at most."""

from datetime import UTC, date, datetime
from typing import Any

import pytest

from atlas import config, paths, work_areas
from atlas.api.contracts.rpc import RpcErrorCode
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_openai import FakeOpenAI, in_session

type Json = dict[str, Any]

SALES = [starter for starter in work_areas.STARTERS if starter["area"] == "sales"]


def _ids(rpc: Rpc, area: str = "sales") -> list[str]:
    return [start["id"] for start in rpc.call("can.list", {"area": area})["starts"]]


def _pinned(starts: list[Json]) -> list[str]:
    return [start["id"] for start in starts if start["pinned"]]


def _start(rpc: Rpc, area: str, start: str) -> Json:
    return next(one for one in rpc.call("can.list", {"area": area})["starts"] if one["id"] == start)


def test_an_areas_starts_come_in_the_tables_order_with_their_words(rpc: Rpc) -> None:
    starts = rpc.call("can.list", {"area": "sales"})["starts"]

    assert [start["id"] for start in starts] == [starter["id"] for starter in SALES]
    first = starts[0]
    assert {key: first[key] for key in ("skill", "title", "say", "whole", "kind", "acts")} == {
        "skill": "prospecting",
        "title": "People to sell to",
        "say": "Find me ",
        "whole": False,
        "kind": "people",
        "acts": False,
    }
    assert (first["mark"], first["needs"], first["app"]) == ("target", None, None)
    assert (first["last_used_at"], first["pinned"]) == (None, False)
    assert rpc.call("can.list", {"area": "make"})["starts"] == []


def test_each_start_says_the_day_it_came_to_atlas(rpc: Rpc) -> None:
    for start in rpc.call("can.list", {"area": "finance"})["starts"]:
        row = next(one for one in work_areas.STARTERS if one["id"] == start["id"])
        day = date.fromisoformat(row["added_at"])
        assert start["added_at"] == datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp()


def test_a_pinned_start_leads_its_area_until_unpinned(rpc: Rpc) -> None:
    rpc.call("can.pin", {"area": "sales", "id": "pipeline-analysis"})
    answer = rpc.call("can.pin", {"area": "sales", "id": "cold-outreach"})

    assert [s["id"] for s in answer["starts"][:2]] == ["pipeline-analysis", "cold-outreach"]
    assert _pinned(answer["starts"]) == ["pipeline-analysis", "cold-outreach"]
    assert _ids(rpc)[:2] == ["pipeline-analysis", "cold-outreach"]
    assert config.setting("work_areas") == {
        "sales": {"pinned": ["pipeline-analysis", "cold-outreach"]}
    }
    assert paths.config_file().read_text().count("work_areas:") == 1

    rpc.call("can.unpin", {"area": "sales", "id": "pipeline-analysis"})

    assert _ids(rpc)[0] == "cold-outreach"
    assert _start(rpc, "sales", "pipeline-analysis")["pinned"] is False
    assert _ids(rpc, "finance")[0] == "cash-forecast"


def test_pinning_twice_ends_as_pinning_once(rpc: Rpc) -> None:
    rpc.call("can.pin", {"area": "sales", "id": "cold-outreach"})
    rpc.call("can.pin", {"area": "sales", "id": "cold-outreach"})
    rpc.call("can.unpin", {"area": "sales", "id": "prospecting"})

    assert config.setting("work_areas") == {"sales": {"pinned": ["cold-outreach"]}}


def test_a_fifth_pin_is_refused_and_changes_nothing(rpc: Rpc) -> None:
    four = ["prospecting", "cold-outreach", "warm-outreach", "pipeline-analysis"]
    for one in four:
        rpc.call("can.pin", {"area": "sales", "id": one})
    before = paths.config_file().read_text()

    with pytest.raises(RpcError) as refused:
        rpc.call("can.pin", {"area": "sales", "id": "sales-inbox"})

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    assert "Four" in refused.value.message
    assert paths.config_file().read_text() == before
    assert _pinned(rpc.call("can.list", {"area": "sales"})["starts"]) == four
    rpc.call("can.pin", {"area": "finance", "id": "cash-forecast"})
    assert _start(rpc, "finance", "cash-forecast")["pinned"] is True


def test_only_a_start_of_the_area_is_pinned(rpc: Rpc) -> None:
    for asked in ({"area": "sales", "id": "cash-forecast"}, {"area": "sales", "id": "no-such"}):
        with pytest.raises(RpcError) as refused:
            rpc.call("can.pin", asked)
        assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    assert config.setting("work_areas") is None


def test_a_hand_edited_line_keeps_only_what_the_area_has(rpc: Rpc) -> None:
    config.save_line(
        "work_areas",
        '{"sales": {"pinned": ["gone", "cold-outreach", 7]}, "legal": {"pinned": ["x"]}}',
    )

    assert _pinned(rpc.call("can.list", {"area": "sales"})["starts"]) == ["cold-outreach"]


@pytest.mark.usefixtures("streaming_chat")
def test_a_start_is_last_used_when_a_chat_was_started_with_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = rpc.call("session.create", {"area": "sales", "starter": "prospecting"})[
        "session_id"
    ]
    fake_openai.reply("On it.", when=in_session(session_id))
    rpc.submit(session_id, "Find me VPs of finance at fintechs")
    started = next(
        chat for chat in rpc.call("session.list")["sessions"] if chat["id"] == session_id
    )

    used = _start(rpc, "sales", "prospecting")["last_used_at"]

    assert used is not None and used <= started["last_activity_at"]
    assert _start(rpc, "sales", "cold-outreach")["last_used_at"] is None
    assert started["starter"] == "prospecting"
