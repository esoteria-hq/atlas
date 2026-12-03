"""Researching a prospect list in Clay from chat: `RunClayResearch` proposes a `credits.spend`
card (Clay, how many companies, each company once, the estimate from the connection's credits per
company and the rep's balance) and runs nothing; Approve starts Clay's runs of up to 100 companies
without the model, keeps checking their results on the clock until they are done (resuming after
a restart), writes each answer, why and source on every row of its company, and the outcome, with
the credits spent as the balance's drop, reaches the session."""

import json
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from atlas.store.db import connect
from atlas.store.prospects import Prospect, make_list
from tests.api.apollo_chat import run_tool
from tests.api.conftest import Waits
from tests.api.model_calls import wait_calls
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.api.tool_results import result_item
from tests.fakes.clock import MovableClock
from tests.fakes.fake_clay import FakeClay
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.waits import until

type Json = dict[str, Any]

LIST = "Sustainability heads"
KEY = "clay-key-acme-0123456789"
FUNCTION = "t_atlas_research"
QUESTION = "Does this company buy carbon credits?"


def found_list(companies: int, *, each: int = 2) -> Json:
    """The list LIST of `each` heads of sustainability at each of `companies` companies, a
    company's people next to each other, as Apollo's people search and bulk match leave it: each
    company's web address known (people search alone gives only its name)."""
    people = [
        Prospect(
            name=f"Anna{n} Weber",
            title="Head of Sustainability",
            company=f"Werk {company} GmbH",
            website=f"werk{company}.de",
            place="Germany",
            apollo_id=f"ap-{n}",
        )
        for n in range(1, companies * each + 1)
        for company in [(n - 1) // each + 1]
    ]
    with closing(connect()) as database:
        made = make_list(
            database,
            name=LIST,
            ask="Heads of sustainability",
            source="apollo",
            search={},
            people=people,
            session_id=None,
            now=1.0,
        )
    return {"list_id": made.list.id, "list": made.list.name}


def connect_clay(
    rpc: Rpc, fake_clay: FakeClay, *, balance: float = 100, credits_per_company: str = "1"
) -> None:
    """Rowan connects Acme Research's Clay with his key and his Atlas research function."""
    fake_clay.add_workspace("ws-acme", "Acme Research", key=KEY, user="u-rowan")
    fake_clay.add_function("ws-acme", FUNCTION)
    fake_clay.set_balance("ws-acme", balance)
    settings = {"function_id": FUNCTION, "credits_per_company": credits_per_company}
    rpc.call("connection.add_key", {"connector": "clay", "key": KEY, "settings": settings})


def propose(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json) -> tuple[str, list[Json]]:
    """A chat run in which the model calls RunClayResearch once; the session and its events."""
    fake_openai.reply(ToolCall("RunClayResearch", arguments, call_id="call-1"))
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]
    return session_id, rpc.submit(session_id, "Check whether they buy carbon credits")


def answer(company: int) -> Json:
    """What the rep's research function finds about Werk `company`: Yes for the odd ones."""
    return {
        "answer": "Yes" if company % 2 else "No",
        "why": f"Werk {company} reports buying offsets.",
        "source": f"https://werk{company}.de/esg",
    }


def answers(*companies: int) -> dict[str, Json]:
    return {f"werk{company}.de": answer(company) for company in companies}


def researched_rows(fake_openai: FakeOpenAI, rpc: Rpc, list_id: str) -> dict[int, Json]:
    """Every row of the list as ReadProspectList reads it, by row number."""
    rows: dict[int, Json] = {}
    page = 1
    while True:
        read, _ = run_tool(
            fake_openai, rpc, "ReadProspectList", {"list": list_id, "rows": "all", "page": page}
        )
        rows.update({row["row"]: row for row in read["rows"]})
        if page >= read["pages"]:
            return rows
        page += 1


def tool_output(fake_openai: FakeOpenAI) -> Json:
    item = result_item(fake_openai, "call-1")
    return json.loads(item["output"])


def test_research_proposes_a_clay_cost_card_counting_each_company_once_and_runs_nothing(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
) -> None:
    found_list(3)
    connect_clay(rpc, fake_clay, balance=100, credits_per_company="3")

    session_id, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})

    card = card_of(events)
    assert (card["kind"], card["session_id"], card["status"]) == (
        "credits.spend",
        session_id,
        "pending",
    )
    assert card["account"] == "Acme Research"
    assert card["summary"] == f"Research “{LIST}” in Clay"
    assert card["spend"] == {
        "app": "Clay",
        "action": f"Research each company: “{QUESTION}”",
        "prospect_list": LIST,
        "count": 3,
        "most": 3,
        "unit": "companies",
        "credits_each": 3.0,
        "estimated_credits": 9.0,
        "balance": 100.0,
        "left_out": 0,
        "warnings": [],
        "outcome": None,
    }
    assert tool_output(fake_openai)["approval_id"] == card["id"]
    assert tool_output(fake_openai)["message"] == (
        f"Proposed: researching 3 companies (6 rows) on “{LIST}” in Clay (about 9 credits; the"
        " user has 100) is waiting for the user's approval in Atlas. Nothing was sent to Clay and"
        " no credits have been spent."
    )
    assert fake_clay.runs == {}


def test_approve_researches_in_runs_of_100_and_writes_each_answer_on_every_row_of_its_company(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
    waits: Waits,
) -> None:
    found = found_list(110)
    connect_clay(rpc, fake_clay, balance=500)
    fake_clay.research(answers(*range(1, 111)))
    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})
    requests_before = len(fake_openai.requests)

    answered = decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert answered["status"] == "sending"
    assert [update["status"] for update in updates] == ["sending", "sent"]
    runs = list(fake_clay.runs.values())
    assert [len(run.items) for run in runs] == [100, 10]
    asked = [item for run in runs for item in run.items]
    assert asked[0]["inputs"] == {
        "company_name": "Werk 1 GmbH",
        "company_domain": "werk1.de",
        "question": QUESTION,
    }
    assert [item["inputs"]["company_domain"] for item in asked] == [
        f"werk{company}.de" for company in range(1, 111)
    ]
    assert len({item["id"] for item in asked}) == 110
    started = [r for r in fake_clay.requests if r.method == "POST" and r.path.endswith("/run")]
    assert [r.path for r in started] == [f"/routines/function:{FUNCTION}/run"] * 2
    assert waits == [30.0]
    assert updates[-1]["spend"]["outcome"] == {
        "said": (
            "Researched 110 companies: 110 answered, about 110 credits spent (your Clay"
            " balance went from 500 to 390)."
        ),
        "credits_spent": 110.0,
        "balance": 390.0,
    }
    assert fake_openai.asked_nothing_new_since(requests_before)
    rows = researched_rows(fake_openai, rpc, found["list_id"])
    assert (
        rows[3]["research"]
        == rows[4]["research"]
        == {
            "question": QUESTION,
            "answer": "No",
            "why": "Werk 2 reports buying offsets.",
            "source": "https://werk2.de/esg",
        }
    )
    assert all(row["research"]["answer"] for row in rows.values())


def next_update(rpc: Rpc) -> Json:
    """The next approval.update's card."""
    while (event := rpc.event())["type"] != "approval.update":
        pass
    return event["payload"]["card"]


def research_runs(fake_clay: FakeClay) -> list[str]:
    """The paths of every run start Clay received."""
    return [r.path for r in fake_clay.requests if r.method == "POST" and r.path.endswith("/run")]


def test_dismiss_sends_nothing_to_clay_and_spends_nothing(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
) -> None:
    found_list(3)
    connect_clay(rpc, fake_clay)
    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})
    asked_before = len(fake_clay.requests)

    dismissed = decide(rpc, card_of(events), "dismiss")
    updates = updates_until_settled(rpc)

    assert dismissed["status"] == "dismissed"
    assert [update["status"] for update in updates] == ["dismissed"]
    assert len(fake_clay.requests) == asked_before
    assert fake_clay.runs == {}


def test_a_slow_run_is_checked_on_the_clock_until_done_waiting_as_long_as_clay_asks(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
    waits: Waits,
    clock: MovableClock,
) -> None:
    found = found_list(3)
    connect_clay(rpc, fake_clay)
    fake_clay.research(answers(1, 2, 3), polls=2)
    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})
    hold = waits.hold = Hold()
    approved_at = clock.now

    decide(rpc, card_of(events), "approve")
    sending = next_update(rpc)
    hold.wait_reached()
    rows_while_running = researched_rows(fake_openai, rpc, found["list_id"])
    pending = [card["status"] for card in rpc.call("approval.list")["cards"]]
    fake_clay.busy(1, retry_after=300)
    hold.release()
    updates = updates_until_settled(rpc)

    assert all("research" not in row for row in rows_while_running.values())
    assert pending == []
    assert [update["status"] for update in [sending, *updates]] == ["sending", "sent"]
    assert waits == [30.0, 300.0, 30.0, 30.0]
    assert clock.now - approved_at == timedelta(seconds=390)
    assert len(research_runs(fake_clay)) == 1
    assert updates[-1]["spend"]["outcome"]["said"] == (
        "Researched 3 companies: 3 answered, about 3 credits spent (your Clay balance went from"
        " 100 to 97)."
    )


def test_companies_clay_couldnt_research_stay_unanswered_and_the_outcome_says_why(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
) -> None:
    found = found_list(3)
    connect_clay(rpc, fake_clay)
    fake_clay.research(answers(1), failures={"werk2.de": "Out of credits."})
    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert updates[-1]["status"] == "sent"
    assert updates[-1]["spend"]["outcome"] == {
        "said": (
            "Researched 3 companies: 1 answered, 2 failed (Clay said: Out of credits.), about 1"
            " credit spent (your Clay balance went from 100 to 99)."
        ),
        "credits_spent": 1.0,
        "balance": 99.0,
    }
    rows = researched_rows(fake_openai, rpc, found["list_id"])
    assert [n for n, row in rows.items() if "research" in row] == [1, 2]


def test_a_second_research_of_the_same_question_covers_only_the_companies_not_answered(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
) -> None:
    found_list(3)
    connect_clay(rpc, fake_clay)
    fake_clay.research(answers(1))
    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})
    decide(rpc, card_of(events), "approve")
    updates_until_settled(rpc)
    # The first chat carries on once its research is done; it must not take the next replies.
    wait_calls(rpc, fake_openai, len(fake_openai.requests))

    _, again = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION.upper()})
    _, other = propose(fake_openai, rpc, {"list": LIST, "question": "Is it hiring?"})

    assert card_of(again)["spend"]["most"] == 2
    assert card_of(other)["spend"]["most"] == 3


@pytest.mark.parametrize(
    ("status", "message", "said"),
    [
        (
            403,
            "Your role can't run functions through the API.",
            "Clay didn't allow this: Your role can't run functions through the API.",
        ),
        (
            404,
            "Routine not found.",
            "Clay can't find that research function, or its API access is off. Check its id"
            " and that API access is on in its Details, then connect again with it.",
        ),
    ],
)
def test_a_run_clay_refuses_to_start_fails_the_card_in_clays_words_and_nothing_is_spent(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
    status: int,
    message: str,
    said: str,
) -> None:
    connect_clay(rpc, fake_clay)
    found_list(3)
    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})
    fake_clay.fail("POST", f"/routines/function:{FUNCTION}/run", status, message)

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert updates[-1]["status"] == "failed"
    assert updates[-1]["problem"] == f"{said} No credits were spent."
    assert updates[-1]["spend"]["outcome"]["said"] == (
        "Researched 3 companies: 0 answered, 3 not run, about 0 credits spent (your Clay balance"
        " went from 100 to 100)."
    )


def test_a_run_start_whose_answer_was_lost_ends_unknown_and_no_run_is_started_again(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
) -> None:
    found_list(110, each=1)
    connect_clay(rpc, fake_clay, balance=500)
    fake_clay.cut_off_starts()
    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert len(research_runs(fake_clay)) == 1
    assert updates[-1]["status"] == "unknown"
    assert updates[-1]["problem"] == (
        "Atlas can't tell whether Clay started researching 100 companies: the answer was lost."
        " Check the function's runs in Clay before asking again. Researched 110 companies: 0"
        " answered, 10 not run, 100 not known, about 0 credits spent (your Clay balance went"
        " from 500 to 500)."
    )


def test_a_run_still_going_after_clays_give_up_time_ends_unknown_with_where_to_check(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
    waits: Waits,
    isolated_home: Path,
) -> None:
    (isolated_home / "config.yaml").write_text("clay:\n  poll_every: 1m\n  give_up_after: 3m\n")
    found_list(3)
    connect_clay(rpc, fake_clay)
    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert waits == [60.0] * 4
    assert len(research_runs(fake_clay)) == 1
    assert updates[-1]["status"] == "unknown"
    assert updates[-1]["problem"] == (
        "Clay was still researching 3 companies after 3 minutes, so Atlas stopped checking."
        " Check the function's runs in Clay before asking again. Researched 3 companies: 0"
        " answered, 3 not known, about 0 credits spent (your Clay balance went from 100 to"
        " 100)."
    )


def test_a_run_ending_in_a_way_atlas_doesnt_know_ends_unknown(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
) -> None:
    found_list(3)
    connect_clay(rpc, fake_clay)
    fake_clay.end_runs("cancelled")
    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert updates[-1]["status"] == "unknown"
    assert updates[-1]["problem"].startswith(
        "Clay ended a run as “cancelled”, which Atlas doesn't know. Check the function's runs"
        " in Clay before asking again."
    )


def test_a_restart_mid_research_carries_on_checking_the_runs_started_and_starts_none_again(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
    waits: Waits,
    clock: MovableClock,
) -> None:
    found = found_list(3)
    connect_clay(rpc, fake_clay)
    session_id, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})
    waits.hold = Hold()
    decide(rpc, card_of(events), "approve")
    next_update(rpc)
    waits.hold.wait_reached()
    [run_id] = fake_clay.runs
    fake_clay.research(answers(1, 2, 3))
    checked = Hold()

    async def wait(seconds: float) -> None:
        await checked.reach()
        clock.now += timedelta(seconds=seconds)

    restarted = create_app(
        openai=fake_openai.client(),
        clock=clock,
        providers=Providers(fake_clay.provider(), wait=wait),
        learn_your_voice=False,
    )
    with rep_client(restarted) as client, client.websocket_connect("/ws") as socket:
        checked.wait_reached()
        checked.release()
        updates = updates_until_settled(Rpc(socket))
        history = Rpc(socket).call("session.history", {"session_id": session_id})

    assert [update["status"] for update in updates] == ["sent"]
    assert list(fake_clay.runs) == [run_id]
    assert len(research_runs(fake_clay)) == 1
    assert updates[-1]["spend"]["outcome"]["said"] == (
        "Researched 3 companies: 3 answered, about 3 credits spent (your Clay balance went from"
        " 100 to 97)."
    )
    reply = history["messages"][-1]
    card = next(part["card"] for part in reply["parts"] if part["kind"] == "approval")
    assert card["status"] == "sent"
    rows = researched_rows(fake_openai, rpc, found["list_id"])
    assert all(row["research"]["answer"] for row in rows.values())


def test_a_research_whose_clay_was_removed_before_a_restart_ends_unknown_with_where_to_check(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
    waits: Waits,
    clock: MovableClock,
) -> None:
    found_list(3)
    connect_clay(rpc, fake_clay)
    session_id, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})
    waits.hold = Hold()
    decide(rpc, card_of(events), "approve")
    next_update(rpc)
    waits.hold.wait_reached()
    [clay] = [c for c in rpc.call("connection.list")["connections"] if c["provider"] == "clay"]
    rpc.call("connection.remove", {"connection_id": clay["id"]})

    restarted = create_app(
        openai=fake_openai.client(),
        clock=clock,
        providers=Providers(fake_clay.provider()),
        learn_your_voice=False,
    )
    with rep_client(restarted) as client, client.websocket_connect("/ws") as socket:
        card: Json = {"status": "sending"}
        for _ in range(50):
            history = Rpc(socket).call("session.history", {"session_id": session_id})
            parts = history["messages"][-1]["parts"]
            card = next(part["card"] for part in parts if part["kind"] == "approval")
            if card["status"] != "sending":
                break

    assert (card["status"], card["problem"]) == (
        "unknown",
        "Clay was disconnected while Atlas was checking on it. Check the function's runs in"
        " Clay before asking again.",
    )
    assert len(research_runs(fake_clay)) == 1


def test_a_research_whose_carrying_on_breaks_after_a_restart_ends_unknown_not_under_way(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
    waits: Waits,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    found_list(3)
    connect_clay(rpc, fake_clay)
    session_id, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})
    waits.hold = Hold()
    decide(rpc, card_of(events), "approve")
    next_update(rpc)
    waits.hold.wait_reached()

    async def breaks(*_args: object) -> None:
        raise RuntimeError("a bug in Atlas")

    monkeypatch.setattr("atlas.approvals.approvals.carry_on", breaks)
    restarted = create_app(
        openai=fake_openai.client(),
        clock=clock,
        providers=Providers(fake_clay.provider()),
        learn_your_voice=False,
    )
    with rep_client(restarted) as client, client.websocket_connect("/ws") as socket:

        def settled() -> Json | None:
            history = Rpc(socket).call("session.history", {"session_id": session_id})
            parts = history["messages"][-1]["parts"]
            card = next(part["card"] for part in parts if part["kind"] == "approval")
            return card if card["status"] != "sending" else None

        card = until(settled)
    assert card["status"] == "unknown"


def test_the_outcome_reaches_the_session_that_proposed_it_with_its_next_message(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
) -> None:
    found_list(3)
    connect_clay(rpc, fake_clay)
    fake_clay.research(answers(1, 2, 3))
    session_id, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})
    from tests.api.action_decisions import commit, woken_told

    commit(fake_openai, rpc, events, edits={"count": 2})
    fake_openai.reply("Two of them answered.")

    rpc.submit(session_id, "How did it go?")

    # A chat card that spends: its outcome wakes Atlas (`api/chat_wakes.py`).
    decided = woken_told(fake_openai.requests)
    assert f"Research “{LIST}” in Clay" in decided
    assert "approved after the user's edits (count now 2), and confirmed done" in decided
    assert (
        "Researched 2 companies: 2 answered, about 2 credits spent (your Clay balance"
        " went from 100 to 98).]" in decided
    )


def test_an_estimate_over_the_balance_says_so_and_cant_be_approved_until_the_count_is_cut(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
) -> None:
    found_list(3)
    connect_clay(rpc, fake_clay, balance=6, credits_per_company="3")
    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})
    card = card_of(events)

    with pytest.raises(RpcError) as refused:
        decide(rpc, card, "approve")
    answered = decide(rpc, card, "approve", {"count": 2})

    warning = (
        "That's more than the 6 credits you have left: cut it to 2 companies or fewer to approve."
    )
    assert card["spend"]["warnings"] == [warning]
    assert refused.value.message == warning
    assert answered["spend"]["estimated_credits"] == 6.0


def test_too_few_clay_actions_left_says_so_and_cant_be_approved_until_the_count_is_cut(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
) -> None:
    found_list(3)
    connect_clay(rpc, fake_clay)
    fake_clay.set_balance("ws-acme", 100, actions=1)
    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})
    card = card_of(events)

    with pytest.raises(RpcError) as refused:
        decide(rpc, card, "approve")
    answered = decide(rpc, card, "approve", {"count": 1})

    warning = (
        "Clay says you have 1 action left this month: cut it to 1 company or fewer to approve,"
        " or upgrade your Clay plan."
    )
    assert card["spend"]["warnings"] == [warning]
    assert refused.value.message == warning
    assert answered["status"] == "sending"


def test_a_balance_clay_wont_share_is_said_on_the_card(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
) -> None:
    found_list(3)
    connect_clay(rpc, fake_clay)
    fake_clay.no_billing_access(KEY)
    fake_clay.research(answers(1, 2, 3))

    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})
    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    spend = card_of(events)["spend"]
    assert (spend["balance"], spend["warnings"]) == (None, ["Clay didn't share your balance."])
    assert (
        "Clay didn't share the user's balance (Clay didn't allow this: Billing-management"
        in (tool_output(fake_openai)["message"])
    )
    assert updates[-1]["status"] == "sent"
    assert updates[-1]["spend"]["outcome"] == {
        "said": (
            "Researched 3 companies: 3 answered, Clay didn't say how many credits were spent."
        ),
        "credits_spent": None,
        "balance": None,
    }


def test_after_research_the_rep_keeps_only_the_companies_that_answered_yes(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
) -> None:
    found = found_list(3)
    connect_clay(rpc, fake_clay)
    fake_clay.research(answers(1, 2, 3))
    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})
    decide(rpc, card_of(events), "approve")
    updates_until_settled(rpc)

    kept, _ = run_tool(
        fake_openai,
        rpc,
        "EditProspectList",
        {"list": found["list_id"], "action": "keep_only", "answer_is": ["yes"]},
    )

    assert (kept["matched"], kept["kept"]) == (4, 4)
    read, _ = run_tool(fake_openai, rpc, "ReadProspectList", {"list": found["list_id"]})
    assert [row["row"] for row in read["rows"]] == [1, 2, 5, 6]


def test_the_rep_can_read_only_the_rows_that_fit_before_dropping_any(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_clay: FakeClay,
) -> None:
    found = found_list(3)
    connect_clay(rpc, fake_clay)
    fake_clay.research(answers(1, 2, 3))
    _, events = propose(fake_openai, rpc, {"list": LIST, "question": QUESTION})
    decide(rpc, card_of(events), "approve")
    updates_until_settled(rpc)

    read, _ = run_tool(
        fake_openai, rpc, "ReadProspectList", {"list": found["list_id"], "answer_is": ["Yes"]}
    )

    assert [row["row"] for row in read["rows"]] == [1, 2, 5, 6]
    assert read["message"] == (f"Rows 1–4 of the 4 kept whose research answer is Yes on “{LIST}”.")
