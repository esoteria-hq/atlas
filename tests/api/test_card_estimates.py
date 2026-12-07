"""Atlas's estimated worth: a card with no open deal behind it may carry Atlas's own estimate, read
as a deal's figure is ("$40,000 Grow · Wingtip's 40-seat plan · Atlas's estimate", How? opening its
arithmetic and sources), which never counts toward the Month line, What Atlas did's totals or a
routine's worth; work that reaches an open deal is worth that deal, so an estimate on it is
refused."""

import functools
import json
import uuid
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from atlas.store import card_headings, execution_cards, sessions, tasks
from atlas.store.db import connect, transaction
from atlas.tools import registry
from atlas.tools.registry import JsonObject
from tests.api.atlas_card_results import RESULT, settled
from tests.api.rpc import Rpc
from tests.api.test_atlas_card_contract import refusals, routine_run
from tests.api.test_ws_card_worth import ACCOUNT, pilot_value
from tests.api.test_ws_card_worth import connected as connected
from tests.api.test_ws_card_worth import pilot as pilot
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail

ESTIMATE = {
    "amount": 40000,
    "currency": "USD",
    "basis": "Wingtip's 40-seat plan",
    "how": "40 seats × $1,000 a year",
    "source": "Wingtip's careers page, 40 sales roles posted this week",
}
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


SIGNATURE = "Thanks,\nSam Lee\nGlobex Inc\n500 Howard St\nSan Francisco, CA 94105"


@pytest.mark.parametrize(
    ("body", "figure", "kept"),
    [
        (f"The renewal is on track.\n{SIGNATURE}", "$94k", False),
        (f"**Budget:** 48000 for the renewal.\n{SIGNATURE}", "$48k", True),
        ("Budget: 48000\nDebug dump:\n" + "[" * 1000 + "1" + "]" * 1000, "$48k", True),
        ("Budget: 48000\nDebug dump:\n" + "[" * 1000 + "1" + "]" * 1000, "$94k", False),
    ],
)
def test_a_figure_in_mail_the_work_read_vouches_only_where_the_mail_writes_it_as_money(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle, body: str, figure: str, kept: bool
) -> None:
    fake_google.mailbox(ACCOUNT).add(Mail("t1", "Sam <sam@globex.com>", "Renewal", text=body))
    said = {**RESULT, "text": f"Globex's renewal is worth {figure}."}
    fake_openai.reply(ToolCall("ReadEmailThread", {"account": ACCOUNT, "thread_id": "t1"}))
    fake_openai.reply(ToolCall("PublishResultCard", said))
    fake_openai.reply(ToolCall("PublishResultCard", RESULT))
    card = settled(rpc, routine_run(rpc))
    assert "Renewal" in str(fake_openai.requests[1]["input"])
    if kept:
        assert refusals(fake_openai) == []
        assert card["communication"] == said["text"]
    else:
        [refused] = refusals(fake_openai)
        assert "dollar figure" in refused
        assert card["communication"] == RESULT["text"]


@pytest.mark.parametrize("estimate", [None, ESTIMATE])
def test_a_publish_reads_what_its_work_read_once_for_its_words_and_its_heading(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    monkeypatch: pytest.MonkeyPatch,
    estimate: JsonObject | None,
) -> None:
    body = "Budget: 48000 for the renewal.\n" + "Notes from the call. " * 20_000
    fake_google.mailbox(ACCOUNT).add(Mail("t1", "Sam <sam@globex.com>", "Renewal", text=body))
    said = {**RESULT, "title": "Globex's $48k renewal", "text": "Globex's renewal is $48k."}
    if estimate is not None:
        said = {**said, "text": "Globex could be a $40,000 deal.", "estimate": estimate}
        said["evidence"] = EVIDENCE
    fake_openai.reply(ToolCall("ReadEmailThread", {"account": ACCOUNT, "thread_id": "t1"}))
    fake_openai.reply(ToolCall("PublishResultCard", said))
    read = card_headings._read.__wrapped__  # pyright: ignore[reportPrivateUsage] - the test counts layouts
    laid_out: list[str] = []

    @functools.lru_cache(maxsize=2)
    def counted(source: str) -> tuple[str, set[float]]:
        laid_out.append(source)
        return read(source)

    monkeypatch.setattr(card_headings, "_read", counted)

    card = settled(rpc, routine_run(rpc))

    assert refusals(fake_openai) == []
    assert card["communication"] == said["text"]
    assert card["title"] == said["title"]
    mail = [source for source in laid_out if "Notes from the call." in source]
    assert len(mail) == 1, f"what the work read was laid out {len(mail)} times"


def _notion_amount(name: str) -> JsonObject:
    amount = {"id": "%3DxY", "type": "number", "number": 48000}
    page = {"object": "page", "id": "1f2e", "properties": {name: amount}}
    return {"object": "list", "results": [page], "connection": "c1", "workspace": "Acme"}


def _pretty_cut(answer: JsonObject) -> JsonObject:
    return {"response_cut": json.dumps(answer, ensure_ascii=False, indent=1)[:-4], "note": "cut"}


MAIL = {"messages": [{"from": "sam@globex.com", "body": "Hi Rowan,\n48k works for us.\nSam"}]}


@pytest.mark.parametrize(
    ("result", "figure", "kept"),
    [
        (_notion_amount("Amount"), "$48k", True),
        (_notion_amount("Employees"), "$48k", False),
        ({"value": [{"name": "Globex", "estimatedvalue": 48000}]}, "$48k", True),
        ({"response": {"properties": {"annualrevenue": "48000"}}}, "$48k", True),
        ({"response": {"total": 1250, "results": []}}, "$1,250", False),
        (_pretty_cut(MAIL), "$48k", True),
        ({"values": [["Deal", "Amount", "Notes"], ["Globex", "48000"]]}, "$48k", True),
        ({"values": [["Region", "Q1", "Q2"], ["West", "48", "213"]]}, "$48,213", False),
    ],
)
def test_a_figure_in_a_stored_tool_result_vouches_only_where_it_is_money(
    rpc: Rpc, result: JsonObject, figure: str, kept: bool
) -> None:
    with closing(connect()) as database, transaction(database):
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="event", model="gpt", now=1.0)
        sessions.add_message(database, session, sessions.Message("user", "Look"), now=1.0)
        stored = sessions.Message(
            "tool", json.dumps(result, ensure_ascii=False), tool_call_id="c1", tool_name="Read"
        )
        sessions.add_message(database, session, stored, now=2.0)
        source = execution_cards.given_words(database, session)
    said = f"Globex's renewal is worth {figure}."
    assert card_headings.unwritten_dollars(said, source) == ([] if kept else [figure])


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
