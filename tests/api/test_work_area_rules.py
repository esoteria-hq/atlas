"""Atlas places its own work in an area by the first rule that answers: a routine's run by its
routine, a run by the skill it loads, a card by the business category of the app it acts in, and a
card in mail, calendar or chat by the Rolodex relationship of the person it reaches. What each rule
places is read back as the desktop reads it (`task.list`, `approval.list`, `trail.list`,
`routine.list`), and `financial.summary { area }` counts only that area's money."""

import time
from contextlib import closing
from typing import Any

import pytest

from atlas.card_kinds import CardKind
from atlas.store import approvals, chat_areas, db, stuck_cards
from atlas.work_areas import WorkArea
from tests.api.routine_tool_calls import creates
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, in_session
from tests.left_out_pages import person
from tests.store.test_financial import QUOTE, apply, halvard, prepare
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

pytestmark = pytest.mark.usefixtures("streaming_chat")


def _chat(fake_openai: FakeOpenAI, rpc: Rpc, *calls: ToolCall, **started_from: str) -> str:
    """A chat started as `started_from` says, whose run makes `calls`; its session id."""
    session_id = rpc.call("session.create", started_from)["session_id"]
    for call in calls:
        fake_openai.reply(call, when=in_session(session_id))
    fake_openai.reply("Done.", when=in_session(session_id))
    rpc.submit(session_id, "Get on with it")
    return session_id


def _task_areas(rpc: Rpc, session_id: str) -> set[object]:
    return {task["area"] for task in rpc.call("task.list", {"session_id": session_id})["tasks"]}


_DEAL_STAGE: Json = {
    "crm": "HubSpot",
    "subject": "deal",
    "word": "deal",
    "crm_id": "18273645",
    "name": "Acme pilot",
    "old": {"stage": "Proposal"},
    "stage": "Contract sent",
    "stages": ["Proposal", "Contract sent", "Closed won"],
}
_MEMO: Json = {
    "app": "Brex",
    "action": "memo_set",
    "lines": [["Merchant", "NOBU MALIBU"], ["New memo", "Dinner with Acme"]],
    "money": {"amount_minor": 18450, "currency": "USD", "display": "$184.50"},
    "warnings": [],
}


def _card(
    session_id: str, kind: CardKind, payload: Json, account: str = "sam@acmecloud.com"
) -> str:
    """A card the chat `session_id` proposes; its id."""
    with closing(db.connect()) as database:
        return approvals.create_card(
            database,
            session_id=session_id,
            tool_call_id=f"call-{kind}-{time.monotonic_ns()}",
            connection_id=None,
            account=account,
            kind=kind,
            payload=payload,
            summary=f"A {kind} card",
            now=1791558000,
        ).id


def _card_area(rpc: Rpc, card_id: str) -> object:
    return next(c for c in rpc.call("approval.list")["cards"] if c["id"] == card_id)["area"]


def _email(to: str) -> Json:
    return {"to": [to], "cc": [], "bcc": [], "subject": "Pricing", "body": "Hi.", "attachments": []}


def _run(rpc: Rpc, routine_id: str) -> str:
    """The routine's run, once it finished; its task id."""
    task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]
    deadline = time.monotonic() + HANG_GUARD
    while rpc.call("execution.get", {"task_id": task_id})["card"]["task"]["status"] != "completed":
        assert time.monotonic() < deadline, "the routine's run never finished"
        time.sleep(0.02)
    return task_id


def test_a_routine_made_in_an_area_chat_runs_in_that_area(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    creates(
        fake_openai,
        {
            "name": "Cold deals",
            "instruction": "Tell me which deals went cold.",
            "schedule": "0 9 1 1 *",
        },
    )
    fake_openai.reply("Saved.")
    chat = rpc.call("session.create", {"area": "sales"})["session_id"]
    rpc.submit(chat, "Every Monday tell me which deals went cold")
    [routine] = rpc.call("routine.list")["routines"]
    fake_openai.reply("Two deals went cold: Acme and Globex.")

    task_id = _run(rpc, routine["id"])

    run = rpc.call("execution.get", {"task_id": task_id})["card"]
    records = rpc.call("trail.list")["records"]
    ran = [r["area"] for r in records if r["id"] == f"run:{task_id}"]
    saved = [r["area"] for r in records if r.get("origin") == "routine_saved"]
    assert routine["area"] == "sales"
    assert run["area"] == run["task"]["area"] == "sales"
    assert ran == saved == ["sales"]


def test_a_routine_made_anywhere_else_runs_in_no_area(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Cold deals",
            "instruction": "Tell me which deals went cold.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]
    fake_openai.reply("Two deals went cold: Acme and Globex.")

    task_id = _run(rpc, routine["id"])

    assert routine["area"] is None
    assert rpc.call("execution.get", {"task_id": task_id})["card"]["area"] is None


def test_work_stopped_on_an_app_takes_that_apps_area(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Deal stages",
            "instruction": "Move my deals' stages from my calls.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]
    fake_openai.reply("HubSpot stopped letting me in.")
    task_id = _run(rpc, routine["id"])

    with closing(db.connect()) as database:
        stuck_cards.mark(
            database,
            task_id,
            "HubSpot no longer accepts Atlas's sign-in.",
            fix="connect",
            connector="hubspot",
            now=1791558000,
        )

    assert rpc.call("execution.get", {"task_id": task_id})["card"]["area"] == "sales"


def test_a_run_takes_the_area_of_the_starter_skill_it_loads(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    prospecting = _chat(fake_openai, rpc, ToolCall("Skill", {"name": "prospecting"}))
    no_starters = _chat(fake_openai, rpc, ToolCall("Skill", {"name": "about-atlas"}))
    # Operations' start for a routine: a chat that makes a routine says nothing of its area.
    routine = _chat(fake_openai, rpc, ToolCall("Skill", {"name": "writing-routines"}))

    assert _task_areas(rpc, prospecting) == {"sales"}
    assert _task_areas(rpc, no_starters) == {None}
    assert _task_areas(rpc, routine) == {None}


def test_a_card_takes_the_area_of_its_apps_business_category(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    crm = _chat(fake_openai, rpc)
    books = _chat(fake_openai, rpc)
    code = _chat(fake_openai, rpc)

    hubspot = _card(crm, "crm.change", _DEAL_STAGE)
    brex = _card(books, "finance.write", _MEMO)
    github = _card(code, "tool.action", {"tool": "github_issue", "arguments": {"app": "github"}})

    assert _card_area(rpc, hubspot) == "sales"
    assert _card_area(rpc, brex) == "finance"
    assert _card_area(rpc, github) is None
    assert _task_areas(rpc, crm) == {"sales"}


def test_a_mail_card_takes_the_area_of_the_person_it_reaches(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    person("Priya Shah", "priya@northwind.io", relationship="prospect")
    person("Tomas Berg", "tomas@freightco.eu", relationship="vendor")
    person("Ana Ruiz", "ana@ruiz.family", relationship="personal")
    cards = {
        to: _card(_chat(fake_openai, rpc), "email.send", _email(to))
        for to in ("priya@northwind.io", "tomas@freightco.eu", "ana@ruiz.family", "new@nobody.io")
    }

    assert {to: _card_area(rpc, card) for to, card in cards.items()} == {
        "priya@northwind.io": "sales",
        "tomas@freightco.eu": "operations",
        "ana@ruiz.family": None,
        "new@nobody.io": None,
    }


def test_the_first_rule_that_answers_keeps_the_chat(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    person("Tomas Berg", "tomas@freightco.eu", relationship="vendor")
    from_finance = _chat(fake_openai, rpc, area="finance")
    by_skill = _chat(fake_openai, rpc, ToolCall("Skill", {"name": "prospecting"}))

    to_vendor = _card(from_finance, "email.send", _email("tomas@freightco.eu"))
    also_to_vendor = _card(by_skill, "email.send", _email("tomas@freightco.eu"))

    assert _card_area(rpc, to_vendor) == "finance"
    assert _card_area(rpc, also_to_vendor) == "sales"


def test_financial_summary_counts_only_the_areas_money(rpc: Rpc) -> None:
    with closing(db.connect()) as database:
        placed: tuple[tuple[str, WorkArea], ...] = (
            ("Halvard quote", "sales"),
            ("Vendor rebate", "operations"),
        )
        for order, area in placed:
            key = prepare(database, order=order, body=f"Ingrid, {QUOTE}")
            card = approvals.find_card(database, key.removeprefix("approval:"))
            assert card is not None
            chat_areas.started_from(database, card.session_id, area=area, starter=None)
            apply(database, key, halvard(order))

    every = rpc.call("financial.summary")
    sales = rpc.call("financial.summary", {"area": "sales"})
    finance = rpc.call("financial.summary", {"area": "finance"})

    assert [figure["amount_cents"] for figure in every["in_play"]] == [148_000_000]
    assert [figure["amount_cents"] for figure in sales["in_play"]] == [74_000_000]
    assert len(sales["outcomes"]) == 1
    assert finance["in_play"] == [] and finance["outcomes"] == []
