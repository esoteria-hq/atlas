"""A research spends only on what its card showed."""

from contextlib import closing
from typing import Any

import pytest

from atlas.store.db import connect
from atlas.store.left_out import leave_out
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.api.test_ws_prospect_research import (
    FUNCTION,
    LIST,
    QUESTION,
    answers,
    connect_clay,
    found_list,
    propose,
    research_runs,
    tool_output,
)
from tests.fakes.fake_clay import FakeClay
from tests.fakes.fake_openai import FakeOpenAI
from tests.left_out_pages import left_out


def leave_out_anna(n: int) -> None:
    with closing(connect()) as database:
        leave_out(database, name=f"Anna{n} Weber", company=f"Werk {n} GmbH", now=2.0)


def asked_domains(fake_clay: FakeClay) -> list[str]:
    return [
        item["inputs"]["company_domain"] for run in fake_clay.runs.values() for item in run.items
    ]


def test_people_the_rep_left_out_are_dropped_before_the_card_and_it_says_how_many(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
) -> None:
    found_list(3, each=1)
    connect_clay(rpc, fake_clay)
    fake_clay.research(answers(1, 2, 3))
    leave_out_anna(1)

    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})
    decide(rpc, card_of(events), "approve")
    updates_until_settled(rpc)

    spend = card_of(events)["body"]["spend"]
    assert (spend["count"], spend["most"], spend["left_out"]) == (2, 2, 1)
    assert tool_output(fake_openai)["message"].endswith(
        "1 person on the list the user left out was dropped from it first."
    )
    assert asked_domains(fake_clay) == ["werk2.de", "werk3.de"]


def test_people_left_out_after_the_card_was_made_arent_researched(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
) -> None:
    found_list(3, each=1)
    connect_clay(rpc, fake_clay)
    fake_clay.research(answers(1, 2, 3))
    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})
    leave_out_anna(2)

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert asked_domains(fake_clay) == ["werk1.de", "werk3.de"]
    assert updates[-1]["status"] == "sent"
    assert updates[-1]["body"]["spend"]["outcome"]["said"].endswith(
        " 1 person you left out since was dropped, not researched."
    )


def test_the_research_function_on_the_card_is_the_one_run_when_the_setting_changes_meanwhile(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
) -> None:
    found_list(3, each=1)
    connect_clay(rpc, fake_clay)
    fake_clay.add_function("ws-acme", "t_costly_research")
    fake_clay.research(answers(1, 2, 3))
    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})
    [clay] = [c for c in rpc.call("connection.list")["connections"] if c["provider"] == "clay"]
    settings = {"function_id": "t_costly_research", "credits_per_company": "1"}
    rpc.call("connection.update", {"connection_id": clay["id"], "settings": settings})

    decide(rpc, card_of(events), "approve")
    updates_until_settled(rpc)

    assert research_runs(fake_clay) == [f"/routines/function:{FUNCTION}/run"]


def test_clay_failing_on_its_side_as_a_run_starts_ends_unknown_with_where_to_check(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
) -> None:
    found_list(3, each=1)
    connect_clay(rpc, fake_clay)
    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})
    fake_clay.fail("POST", f"/routines/function:{FUNCTION}/run", 502, "Bad gateway")

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert updates[-1]["status"] == "unknown"
    assert updates[-1]["lifecycle"]["problem"].startswith(
        "Atlas can't tell whether Clay started researching 3 companies: the answer was lost."
        " Check the function's runs in Clay before asking again."
    )


def test_excluding_a_person_while_clay_starts_the_first_batch_prevents_the_next_spend(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_clay: FakeClay
) -> None:
    found_list(101, each=1)
    connect_clay(rpc, fake_clay, balance=250)
    fake_clay.research(answers(*range(1, 102)))
    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION, "count": 101})
    hold = fake_clay.hold_first_start()
    decide(rpc, card_of(events), "approve")
    hold.wait_reached()
    try:
        left_out("anna101@werk101.de", by="user", name="Anna101 Weber")
    finally:
        hold.release()
    updates = updates_until_settled(rpc)
    assert "werk101.de" not in asked_domains(fake_clay)
    assert len(asked_domains(fake_clay)) == 100
    assert updates[-1]["status"] == "sent"
    assert "1 person you left out since" in updates[-1]["body"]["spend"]["outcome"]["said"]


@pytest.mark.parametrize("bad_rows", [[], [0], [-1], ["1"], [True], "1"])
def test_invalid_or_empty_rows_argument_is_refused_without_proposing_whole_list(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
    bad_rows: Any,
) -> None:
    found_list(3, each=1)
    connect_clay(rpc, fake_clay)

    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION, "rows": bad_rows})

    out = tool_output(fake_openai)
    assert "error" in out
    assert not any(event.get("type") == "approval.created" for event in events)
