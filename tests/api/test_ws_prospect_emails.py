"""Getting emails for a prospect list from chat: `FindApolloEmails` proposes a `credits.spend`
card with Apollo's estimate and the rep's balance and spends nothing; Approve runs Apollo's bulk
match ten at a time without the model, writes the emails onto the rows and records the credits
spent; Edit changes how many; Dismiss spends nothing; a cut-off run ends unknown."""

import json
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from atlas.store.db import connect
from atlas.store.left_out import leave_out
from atlas.store.prospects import Prospect, make_list
from tests.api.apollo_chat import connect_apollo, run_tool
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.api.tool_results import result_item
from tests.fakes.clock import MovableClock
from tests.fakes.fake_apollo import (
    CREDIT_USAGE,
    OUT_OF_CREDITS,
    ApolloPerson,
    ApolloUser,
    FakeApollo,
)
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall

type Json = dict[str, Any]

ROWAN = ApolloUser("u-rowan", "rowan@example.com", name="Rowan K", team_id="t-esoteria")
LIST = "Sustainability heads"


def head(n: int, *, email: bool = True) -> ApolloPerson:
    return ApolloPerson(
        person_id=f"ap-{n}",
        first_name=f"Anna{n}",
        last_name="Weber",
        title="Head of Sustainability",
        company=f"Werk {n} GmbH",
        domain=f"werk{n}.de",
        employees=800,
        country="Germany",
        email=f"anna{n}@werk{n}.de" if email else "",
    )


def found_list(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo, people: int
) -> Json:
    """Rowan connects Apollo and finds `people` heads of sustainability into the list LIST."""
    connect_apollo(rpc, browser, fake_apollo, ROWAN)
    fake_apollo.add_people(*(head(n, email=n % 4 != 0) for n in range(1, people + 1)))
    found, _ = run_tool(
        fake_openai,
        rpc,
        "FindApolloProspects",
        {"name": LIST, "titles": ["head of sustainability"]},
    )
    return found


def propose(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json) -> tuple[str, list[Json]]:
    """A chat run in which the model calls FindApolloEmails once; the session and its events."""
    rpc.settle_review_turns()
    fake_openai.reply(ToolCall("FindApolloEmails", arguments, call_id="call-1"))
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]
    return session_id, rpc.submit(session_id, "Get their emails")


def tool_output(fake_openai: FakeOpenAI) -> Json:
    item = result_item(fake_openai, "call-1")
    return json.loads(item["output"])


def test_getting_emails_proposes_a_cost_card_with_the_estimate_and_balance_and_spends_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    found_list(fake_openai, rpc, browser, fake_apollo, 25)
    fake_apollo.credits = 70

    session_id, events = propose(fake_openai, rpc, {"list": LIST})

    card = card_of(events)
    assert card["kind"] == "credits.spend"
    assert card["session_id"] == session_id
    assert card["account"] == "rowan@example.com"
    assert card["summary"] == f"Get emails from Apollo for “{LIST}”"
    assert card["status"] == "pending"
    assert card["spend"] == {
        "app": "Apollo",
        "action": "Get work emails",
        "prospect_list": LIST,
        "count": 25,
        "most": 25,
        "unit": "people",
        "credits_each": 1.0,
        "estimated_credits": 25.0,
        "balance": 70.0,
        "left_out": 0,
        "warnings": [],
        "outcome": None,
    }
    assert tool_output(fake_openai)["message"] == (
        f"Proposed: getting emails from Apollo for 25 people on “{LIST}” (about 25 credits; the"
        " user has 70) is waiting for the user's approval in Atlas. No credits have been spent."
    )
    assert tool_output(fake_openai)["approval_id"] == card["id"]
    assert fake_apollo.bulk_matches == []
    assert fake_apollo.credits == 70


def test_approve_matches_the_list_ten_at_a_time_writes_the_emails_and_records_credits_spent(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    found = found_list(fake_openai, rpc, browser, fake_apollo, 25)
    fake_apollo.credits = 70
    _, events = propose(fake_openai, rpc, {"list": LIST})
    requests_before = len(fake_openai.requests)

    answered = decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert answered["status"] == "sending"
    assert [update["status"] for update in updates] == ["sending", "sent"]
    assert [[d["id"] for d in match["details"]] for match in fake_apollo.bulk_matches] == [
        [f"ap-{n}" for n in range(1, 11)],
        [f"ap-{n}" for n in range(11, 21)],
        [f"ap-{n}" for n in range(21, 26)],
    ]
    assert all(match["reveal_personal_emails"] is False for match in fake_apollo.bulk_matches)
    assert updates[-1]["spend"]["outcome"] == {
        "said": "Looked up 25 people: found 19 emails, 19 credits spent.",
        "credits_spent": 19.0,
        "balance": 51.0,
    }
    assert updates[-1]["problem"] is None
    assert fake_openai.asked_nothing_new_since(requests_before)
    read, _ = run_tool(fake_openai, rpc, "ReadProspectList", {"list": found["list_id"]})
    rows = {row["row"]: row for row in read["rows"]}
    assert (rows[1]["email"], rows[1]["email_status"]) == ("anna1@werk1.de", "verified")
    assert "email" not in rows[4]
    assert rows[4]["email_status"] == "unavailable"
    assert found["rows"][0] == {
        "row": 1,
        "name": "Anna1 We***r",
        "title": "Head of Sustainability",
        "company": "Werk 1 GmbH",
    }
    assert {key: rows[1][key] for key in ("name", "website", "place", "linkedin")} == {
        "name": "Anna1 Weber",
        "website": "werk1.de",
        "place": "Germany",
        "linkedin": "http://www.linkedin.com/in/ap-1",
    }
    assert (rows[4]["name"], rows[4]["website"]) == ("Anna4 Weber", "werk4.de")


def test_edit_changes_how_many_and_only_the_first_that_many_without_an_email_are_looked_up(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    found_list(fake_openai, rpc, browser, fake_apollo, 25)
    _, events = propose(fake_openai, rpc, {"list": LIST, "count": 20})
    proposed = card_of(events)

    answered = decide(rpc, proposed, "approve", {"count": 12})
    updates = updates_until_settled(rpc)

    assert proposed["spend"]["count"] == 20
    assert answered["edited"] is True
    assert (answered["spend"]["count"], answered["spend"]["estimated_credits"]) == (12, 12.0)
    assert [len(match["details"]) for match in fake_apollo.bulk_matches] == [10, 2]
    assert updates[-1]["spend"]["outcome"]["said"] == (
        "Looked up 12 people: found 9 emails, 9 credits spent."
    )


def test_a_second_spend_covers_only_the_rows_not_looked_up_yet(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    found_list(fake_openai, rpc, browser, fake_apollo, 25)
    _, events = propose(fake_openai, rpc, {"list": LIST, "count": 12})
    decide(rpc, card_of(events), "approve")
    updates_until_settled(rpc)

    _, events = propose(fake_openai, rpc, {"list": LIST})

    assert card_of(events)["spend"]["count"] == 13
    assert card_of(events)["spend"]["most"] == 13


def test_a_count_outside_the_list_is_refused_and_nothing_is_spent(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    found_list(fake_openai, rpc, browser, fake_apollo, 5)
    _, events = propose(fake_openai, rpc, {"list": LIST})

    with pytest.raises(RpcError) as refused:
        decide(rpc, card_of(events), "approve", {"count": 6})
    with pytest.raises(RpcError) as words:
        decide(rpc, card_of(events), "approve", {"text": "more"})

    assert refused.value.code == -32602
    assert refused.value.message == "Say how many: 1 to 5."
    assert words.value.code == -32602
    assert fake_apollo.bulk_matches == []


def test_dismiss_spends_nothing_and_asks_apollo_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    found_list(fake_openai, rpc, browser, fake_apollo, 5)
    _, events = propose(fake_openai, rpc, {"list": LIST})
    calls_before = len(fake_apollo.tool_calls)

    dismissed = decide(rpc, card_of(events), "dismiss")
    updates = updates_until_settled(rpc)

    assert dismissed["status"] == "dismissed"
    assert [update["status"] for update in updates] == ["dismissed"]
    assert len(fake_apollo.tool_calls) == calls_before
    assert fake_apollo.credits == 100


def test_an_estimate_over_the_balance_says_so_and_cant_be_approved_until_the_count_is_cut(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    found_list(fake_openai, rpc, browser, fake_apollo, 25)
    fake_apollo.credits = 8
    _, events = propose(fake_openai, rpc, {"list": LIST})
    card = card_of(events)

    with pytest.raises(RpcError) as refused:
        decide(rpc, card, "approve")
    answered = decide(rpc, card, "approve", {"count": 8})
    updates_until_settled(rpc)

    warning = (
        "That's more than the 8 credits you have left: cut it to 8 people or fewer to approve."
    )
    assert card["spend"]["warnings"] == [warning]
    assert tool_output(fake_openai)["warnings"] == [warning]
    assert refused.value.message == warning
    assert answered["spend"]["count"] == 8
    assert answered["spend"]["warnings"] == []


def test_a_balance_apollo_wont_say_is_unknown_on_the_card(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    found_list(fake_openai, rpc, browser, fake_apollo, 3)
    fake_apollo.fail(CREDIT_USAGE, "You don't have permission to view credit usage.")

    _, events = propose(fake_openai, rpc, {"list": LIST})
    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert card_of(events)["spend"]["balance"] is None
    assert card_of(events)["spend"]["warnings"] == [
        "Apollo didn't say how many credits you have left."
    ]
    assert "Apollo didn't say how many the user has" in tool_output(fake_openai)["message"]
    assert updates[-1]["status"] == "sent"
    assert updates[-1]["spend"]["outcome"] == {
        "said": "Looked up 3 people: found 3 emails, 3 credits spent.",
        "credits_spent": 3.0,
        "balance": None,
    }


def test_without_apollos_report_the_credits_spent_are_the_balances_drop(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    found_list(fake_openai, rpc, browser, fake_apollo, 8)
    fake_apollo.reports_credits = False
    _, events = propose(fake_openai, rpc, {"list": LIST})

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert updates[-1]["spend"]["outcome"] == {
        "said": "Looked up 8 people: found 6 emails, about 6 credits spent.",
        "credits_spent": 6.0,
        "balance": 94.0,
    }


def test_running_out_of_credits_mid_way_stops_in_apollos_words_keeping_what_was_found(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    found = found_list(fake_openai, rpc, browser, fake_apollo, 25)
    _, events = propose(fake_openai, rpc, {"list": LIST})
    fake_apollo.credits = 10
    decide(rpc, card_of(events), "approve")

    updates = updates_until_settled(rpc)

    assert len(fake_apollo.bulk_matches) == 2
    assert updates[-1]["status"] == "failed"
    assert updates[-1]["problem"] == (
        f"Apollo said: {OUT_OF_CREDITS} Looked up 10 of 25 people: found 8 emails, 8 credits spent."
    )
    assert updates[-1]["spend"]["outcome"]["balance"] == 2.0
    read, _ = run_tool(
        fake_openai, rpc, "ReadProspectList", {"list": found["list_id"], "has_email": True}
    )
    assert [row["row"] for row in read["rows"]] == [1, 2, 3, 5, 6, 7, 9, 10]


def test_no_credits_left_is_answered_in_words_with_no_card(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    found_list(fake_openai, rpc, browser, fake_apollo, 5)
    fake_apollo.credits = 0

    result, step = run_tool(fake_openai, rpc, "FindApolloEmails", {"list": LIST})

    assert result["message"] == (
        "Apollo says the user has no credits left for emails this cycle, so no card was proposed:"
        " the user can buy more or wait for the next cycle in Apollo."
    )
    assert step["ok"] is True
    assert rpc.call("approval.list")["cards"] == []
    assert fake_apollo.bulk_matches == []


def test_a_run_cut_off_mid_way_ends_unknown_with_where_to_check_and_is_never_tried_again(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    found_list(fake_openai, rpc, browser, fake_apollo, 25)
    fake_apollo.cut_off_bulk_match(after=1)
    _, events = propose(fake_openai, rpc, {"list": LIST})

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert len(fake_apollo.bulk_matches) == 2
    assert updates[-1]["status"] == "unknown"
    assert updates[-1]["problem"] == (
        "Atlas can't tell whether Apollo found emails and spent credits for the last 10 people:"
        " check Credit usage in Apollo's settings before asking again. Looked up 10 of 25"
        " people: found 8 emails, about 15 credits spent."
    )


def test_the_outcome_reaches_the_session_that_proposed_it_with_its_next_message(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    found_list(fake_openai, rpc, browser, fake_apollo, 25)
    session_id, events = propose(fake_openai, rpc, {"list": LIST})
    from tests.api.action_decisions import commit, woken_told

    commit(fake_openai, rpc, events, edits={"count": 10})
    fake_openai.reply("Found them.")

    rpc.submit(session_id, "Did it work?")

    # A chat card that spends: its outcome wakes Atlas (`api/chat_wakes.py`).
    decided = woken_told(fake_openai.requests)
    assert f"Get emails from Apollo for “{LIST}”" in decided
    assert "approved after the user's edits (count now 10), and confirmed done" in decided
    assert "Looked up 10 people: found 8 emails, 8 credits spent.]" in decided


def test_asking_for_phones_says_atlas_cant_get_them_yet_and_proposes_emails_only(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    found_list(fake_openai, rpc, browser, fake_apollo, 5)

    _, events = propose(fake_openai, rpc, {"list": LIST, "phones": True})

    assert card_of(events)["spend"]["estimated_credits"] == 5.0
    assert tool_output(fake_openai)["message"].endswith(
        "Atlas can't get phone numbers from Apollo yet (Apollo sends them later, to a web address"
        " Atlas doesn't have), so the card gets emails only."
    )


def test_a_spend_cut_off_by_a_restart_is_unknown_and_never_run_again(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_apollo: FakeApollo,
    clock: MovableClock,
) -> None:
    found_list(fake_openai, rpc, browser, fake_apollo, 5)
    session_id, events = propose(fake_openai, rpc, {"list": LIST})
    hold = fake_apollo.bulk_match_hold = Hold()
    decide(rpc, card_of(events), "approve")
    hold.wait_reached()

    restarted = create_app(
        openai=fake_openai.client(), clock=clock, providers=Providers(fake_apollo.provider())
    )
    with rep_client(restarted) as client, client.websocket_connect("/ws") as socket:
        history = Rpc(socket).call("session.history", {"session_id": session_id})
    hold.release()
    updates_until_settled(rpc)

    reply = history["messages"][-1]
    card = next(part["card"] for part in reply["parts"] if part["kind"] == "approval")
    assert (card["kind"], card["status"], card["problem"]) == (
        "credits.spend",
        "unknown",
        "Atlas can't tell how many credits were spent: check your credit usage in the app"
        " before asking again.",
    )
    assert len(fake_apollo.bulk_matches) == 1


def test_apollo_failing_on_its_side_mid_way_ends_unknown_with_where_to_check(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    found_list(fake_openai, rpc, browser, fake_apollo, 25)
    fake_apollo.fail_on_its_side(after=1)
    _, events = propose(fake_openai, rpc, {"list": LIST})

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert len(fake_apollo.bulk_matches) == 2
    assert updates[-1]["status"] == "unknown"
    assert updates[-1]["problem"].startswith(
        "Atlas can't tell whether Apollo found emails and spent credits for the last 10 people:"
        " check Credit usage in Apollo's settings before asking again."
    )


def leave_out_anna(n: int) -> None:
    with closing(connect()) as database:
        leave_out(database, name=f"Anna{n} Weber", company=f"Werk {n} GmbH", now=2.0)


def test_people_the_rep_left_out_are_dropped_before_the_card_and_it_says_how_many(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    found_list(fake_openai, rpc, browser, fake_apollo, 25)
    leave_out_anna(1)

    _, events = propose(fake_openai, rpc, {"list": LIST})
    decide(rpc, card_of(events), "approve")
    updates_until_settled(rpc)

    spend = card_of(events)["spend"]
    assert (spend["count"], spend["most"], spend["left_out"]) == (24, 24, 1)
    assert tool_output(fake_openai)["message"].endswith(
        "1 person on the list the user left out was dropped from it first."
    )
    asked = [d["id"] for match in fake_apollo.bulk_matches for d in match["details"]]
    assert "ap-1" not in asked
    assert len(asked) == 24


def test_people_left_out_after_the_card_was_made_arent_looked_up(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    found_list(fake_openai, rpc, browser, fake_apollo, 25)
    _, events = propose(fake_openai, rpc, {"list": LIST})
    leave_out_anna(2)

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    asked = [d["id"] for match in fake_apollo.bulk_matches for d in match["details"]]
    assert "ap-2" not in asked
    assert len(asked) == 24
    assert updates[-1]["status"] == "sent"
    assert updates[-1]["spend"]["outcome"]["said"].endswith(
        " 1 person you left out since was dropped, not looked up."
    )


def test_an_email_goes_only_on_the_row_whose_apollo_person_it_is(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    connect_apollo(rpc, browser, fake_apollo, ROWAN)
    with closing(connect()) as database:
        people = [
            Prospect(name="Anna Weber", company="Werk 1 GmbH", website="werk1.de"),
            Prospect(name="Jonas Roth", company="Werk 2 GmbH", apollo_id="ap-2"),
        ]
        made = make_list(
            database,
            name=LIST,
            ask="Heads",
            source="apollo",
            search={},
            people=people,
            session_id=None,
            now=1.0,
        )
    # Apollo answers a match for someone else, and none for Jonas.
    someone = {"id": "ap-9", "email": "someone@else.de", "email_status": "verified"}
    fake_apollo.answer("apollo_people_bulk_match", {"matches": [someone], "credits_consumed": 1})
    _, events = propose(fake_openai, rpc, {"list": LIST})

    decide(rpc, card_of(events), "approve")
    updates_until_settled(rpc)

    read, _ = run_tool(fake_openai, rpc, "ReadProspectList", {"list": made.list.id})
    assert [row.get("email", "") for row in read["rows"]] == ["", ""]
    assert [[d.get("id") for d in m["details"]] for m in fake_apollo.bulk_matches] == [["ap-2"]]


def test_a_chat_task_leaves_the_cost_card_waiting_and_spends_only_on_approve(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    """The rep's request carries out most actions at once, but never a spend of their credits
    (docs/adr/2026-10-11-spending-credits-and-launching-a-campaign-still-wait-for-the-rep.md)."""
    found_list(fake_openai, rpc, browser, fake_apollo, 5)
    fake_apollo.credits = 70

    session_id, events = propose(fake_openai, rpc, {"list": LIST})

    with closing(connect()) as database:
        [(tasks,)] = database.execute(
            "SELECT count(*) FROM tasks WHERE session_id = ?", (session_id,)
        ).fetchall()
        [(requested,)] = database.execute("SELECT count(*) FROM requested_actions").fetchall()
    assert tasks == 1
    assert requested == 0
    card = card_of(events)
    assert card["status"] == "pending"
    assert [waiting["id"] for waiting in rpc.call("approval.list")["cards"]] == [card["id"]]
    assert "action_id" not in tool_output(fake_openai)
    assert fake_apollo.bulk_matches == []

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert len(fake_apollo.bulk_matches) == 1
