"""Atlas's estimated worth: a card with no open deal behind it may carry Atlas's own estimate, read
as a deal's figure is ("$40,000 Grow · Wingtip's 40-seat plan · Atlas's estimate", How? opening its
arithmetic and sources), which never counts toward the Month line, What Atlas did's totals or a
routine's worth; work that reaches an open deal is worth that deal, so an estimate on it is
refused."""

import uuid
from contextlib import closing

from fastapi.testclient import TestClient

from atlas.store import card_headings, sessions, tasks
from atlas.store.db import connect, transaction
from atlas.tools import registry
from tests.api.atlas_card_results import RESULT, settled
from tests.api.rpc import Rpc
from tests.api.test_atlas_card_contract import refusals, routine_run
from tests.api.test_ws_card_worth import ACCOUNT, pilot_value
from tests.api.test_ws_card_worth import connected as connected
from tests.api.test_ws_card_worth import pilot as pilot
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

ESTIMATE = {
    "amount": 40000,
    "currency": "USD",
    "basis": "Wingtip's 40-seat plan",
    "how": "40 seats × $1,000 a year",
    "source": "Wingtip's careers page, 40 sales roles posted this week",
}
# What the work read: the seat count and the seat price the arithmetic uses.
EVIDENCE = ["Wingtip posted 40 sales roles this week.", "The plan is $1,000 a seat a year."]


def test_an_estimate_never_counts_toward_the_month_line_or_a_routines_worth(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(
        ToolCall("PublishResultCard", {**RESULT, "estimate": ESTIMATE, "evidence": EVIDENCE})
    )
    card = settled(rpc, routine_run(rpc))
    assert card["estimate"] == {
        "amount_cents": 4_000_000,
        "currency": "USD",
        "basis": "Wingtip's 40-seat plan",
        "how": "40 seats × $1,000 a year",
        "source": "Wingtip's careers page, 40 sales roles posted this week",
    }
    assert rpc.call("worth.tally")["figures"] == []
    listed = rpc.call("routine.list")
    assert listed["worth"] == []
    assert [routine["worth"] for routine in listed["routines"]] == [[]]


def test_an_estimate_on_work_that_reaches_an_open_deal_is_refused(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, pilot: str
) -> None:
    fake_openai.reply(
        ToolCall(
            "email_send",
            {
                "account": ACCOUNT,
                "to": ["priya@acme.com"],
                "subject": "Pilot",
                "body": "Here is the pilot plan.",
            },
        )
    )
    told = {**RESULT, "intent": "prepared_action"}
    fake_openai.reply(ToolCall("PublishResultCard", {**told, "estimate": ESTIMATE}))
    fake_openai.reply(ToolCall("PublishResultCard", told))
    card = settled(rpc, routine_run(rpc))
    [refused] = refusals(fake_openai)
    assert "open deal" in refused
    assert card["estimate"] is None
    assert [review["value"]["deal_id"] for review in card["reviews"]] == [pilot]
    assert card["worth"] == {**pilot_value(), "deal_id": pilot}


def test_work_about_an_item_someone_on_an_open_deal_is_on_carries_that_deals_worth(
    rpc: Rpc, clock: MovableClock, pilot: str
) -> None:
    now = clock.now.timestamp()
    with closing(connect()) as database, transaction(database):
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="event", model="gpt", now=now)
        message = sessions.add_message(database, session, sessions.Message("user", "Look"), now=now)
        task = tasks.begin(
            database,
            session_id=session,
            message_id=message,
            instruction="Look into the thread",
            trigger="event",
            toolset="proactive",
            owner="atlas",
            now=now,
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,visible,communication) VALUES(?,NULL,?,?,'event','obs-1',1,?)",
            (task.id, "Priya asked about the pilot", now, "Priya wants the pilot plan."),
        )
        database.execute(
            "INSERT INTO proactive_observations(id,source,connection_id,resource,version,"
            "occurred_at,received_at,context_json) VALUES('obs-1','mail.changed','c','m','v1',?,?,"
            "'{}')",
            (now, now),
        )
        database.execute(
            "INSERT INTO app_items(observation_id,app,title,state,people_json,link)"
            " VALUES('obs-1','Gmail','Pilot plan',NULL,?,NULL)",
            ('["priya@acme.com"]',),
        )
    card = rpc.call("execution.get", {"task_id": task.id})["card"]
    assert card["worth"] == {**pilot_value(), "deal_id": pilot}


def test_an_estimate_on_an_answer_card_is_refused(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    answer = {**RESULT, "category": "answer"}
    fake_openai.reply(ToolCall("PublishResultCard", {**answer, "estimate": ESTIMATE}))
    fake_openai.reply(ToolCall("PublishResultCard", answer))
    card = settled(rpc, routine_run(rpc))
    [refused] = refusals(fake_openai)
    assert "Answer" in refused
    assert (card["category"], card["estimate"]) == ("answer", None)


def test_an_estimates_arithmetic_uses_only_figures_the_work_read(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "estimate": ESTIMATE}))
    fake_openai.reply(
        ToolCall("PublishResultCard", {**RESULT, "estimate": ESTIMATE, "evidence": EVIDENCE})
    )
    card = settled(rpc, routine_run(rpc))
    [refused] = refusals(fake_openai)
    assert "dollar figure" in refused
    assert card["estimate"]["how"] == "40 seats × $1,000 a year"


def test_an_estimate_says_what_it_is_for_how_it_was_worked_out_and_where_from(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    unsaid = {key: value for key, value in ESTIMATE.items() if key != "source"}
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "estimate": unsaid}))
    fake_openai.reply(ToolCall("PublishResultCard", RESULT))
    card = settled(rpc, routine_run(rpc))
    [refused] = refusals(fake_openai)
    assert "estimate" in refused
    assert card["estimate"] is None


def test_an_estimate_of_a_billion_or_more_is_refused(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    fake_openai.reply(
        ToolCall("PublishResultCard", {**RESULT, "estimate": {**ESTIMATE, "amount": 1e9}})
    )
    fake_openai.reply(ToolCall("PublishResultCard", RESULT))
    card = settled(rpc, routine_run(rpc))
    [refused] = refusals(fake_openai)
    assert "estimate" in refused
    assert card["estimate"] is None


def test_an_estimate_in_euros_never_vouches_for_a_dollar_figure_in_the_text(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    euros = {**ESTIMATE, "currency": "EUR", "how": "40 seats × €1,000 a year"}
    said = {**RESULT, "text": "Acme could be a $40,000 deal."}
    fake_openai.reply(ToolCall("PublishResultCard", {**said, "estimate": euros}))
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "estimate": euros}))
    card = settled(rpc, routine_run(rpc))
    [refused] = refusals(fake_openai)
    assert "dollar figure" in refused
    assert card["estimate"]["currency"] == "EUR"


def test_a_dollar_estimate_vouches_for_the_same_figure_in_the_text(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    said = {**RESULT, "text": "Acme could be a $40,000 deal.", "evidence": EVIDENCE}
    fake_openai.reply(ToolCall("PublishResultCard", {**said, "estimate": ESTIMATE}))
    card = settled(rpc, routine_run(rpc))
    assert refusals(fake_openai) == []
    assert card["communication"] == said["text"]


def test_the_heading_limit_the_tool_offers_is_the_one_the_heading_check_keeps() -> None:
    [offered] = [
        tool for tool in registry.definitions("proactive") if tool["name"] == "PublishResultCard"
    ]
    assert offered["parameters"]["properties"]["title"]["maxLength"] == card_headings.MOST_CHARS
