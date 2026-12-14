"""Atlas places its own work in an area by the first rule that answers: a routine's run by its
routine, a run by the skill it loads, a card by the business category of the app it acts in, and a
card in mail, calendar or chat by the Rolodex relationship of the person it reaches. What each rule
places is read back as the desktop reads it (`task.list`, `approval.list`, `trail.list`,
`routine.list`), and `financial.summary { area }` counts only that area's money. A card in a chat
the user started from an area page is that area's; any other card keeps the area its own rules
give it, whatever its chat's, and takes its chat's when they give none."""

import sqlite3
import time
from collections import Counter
from contextlib import closing
from typing import Any

import pytest

from atlas.card_kinds import CardKind
from atlas.store import (
    action_reviews,
    approvals,
    chat_areas,
    custom_mcp,
    db,
    rolodex_people,
    sessions,
    stuck_cards,
    tasks,
)
from atlas.store.financial_models import Assessment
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


def _applied(database: sqlite3.Connection, key: str, assessment: Assessment) -> None:
    """`assessment` kept as the research of the card `key`, once the engine's own research loop,
    which may claim the card first, lets it go."""
    deadline = time.monotonic() + HANG_GUARD
    while True:
        try:
            return apply(database, key, assessment)
        except (AssertionError, ValueError):
            assert time.monotonic() < deadline, "the engine never let the card's research go"
            time.sleep(0.05)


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
    assert _card_area(rpc, github) == "operations"
    assert _task_areas(rpc, crm) == {"sales"}


def test_a_held_write_takes_the_area_of_the_app_its_tool_works_in(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    """A held Notion edit names Notion only by its tool, as the edit's card stores it: Notion is a
    docs app, so the edit is Operations' though its chat is Sales'."""
    prospecting = _chat(fake_openai, rpc, ToolCall("Skill", {"name": "prospecting"}))
    edit: Json = {
        "tool": "EditNotionPage",
        "arguments": {
            "page_id": "Acme pilot plan",
            "old_text": "Kickoff: to be set",
            "new_text": "Kickoff: Thursday at 2",
            "connection": "conn-notion",
        },
        "context": None,
    }

    notion = _card(prospecting, "tool.action", edit, account="Northwind Notion")

    assert _card_area(rpc, notion) == "operations"
    assert _task_areas(rpc, prospecting) == {"sales"}


def test_a_slack_post_to_a_channel_takes_its_chats_area(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    prospecting = _chat(fake_openai, rpc, ToolCall("Skill", {"name": "prospecting"}))
    post: Json = {
        "workspace": "Northwind",
        "workspace_address": "northwind.slack.com",
        "destination": {
            "channel_id": "C0DEALS",
            "label": "#deals",
            "kind": "channel",
            "shared": False,
            "members": 6,
        },
        "thread": None,
        "text": "Acme pilot: kickoff held.",
        "people": {},
        "channels": {},
        "files": [],
    }

    channel = _card(prospecting, "slack.send", post)

    assert _card_area(rpc, channel) == "sales"


def _hosted(preset: str, name: str, url: str) -> str:
    """The user's connection to the hosted app `preset`; its id."""
    with closing(db.connect()) as database:
        return custom_mcp.save(
            database, name=name, url=url, auth="oauth", tools=[], now=1791558000, preset_id=preset
        ).id


def test_a_card_in_a_hosted_app_takes_the_area_of_that_apps_business_category(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    """Marketing's publishing apps are hosted ones: a Buffer post Atlas drafts is Marketing's,
    and a hosted app no table names takes its catalog category's area (Outreach: Sales)."""
    apps = {
        "buffer": _hosted("buffer", "Buffer", "https://mcp.buffer.com/mcp"),
        "outreach": _hosted("outreach", "Outreach", "https://api.outreach.io/mcp"),
    }
    cards: dict[str, str] = {}
    for app, connection in apps.items():
        with closing(db.connect()) as database:
            cards[app] = approvals.create_card(
                database,
                session_id=_chat(fake_openai, rpc),
                tool_call_id=f"call-{app}",
                connection_id=connection,
                account=app,
                kind="tool.action",
                payload={"tool": "RunAppAction", "arguments": {"app": "custom_mcp"}},
                summary=f"A {app} card",
                now=1791558000,
            ).id

    assert {app: _card_area(rpc, card) for app, card in cards.items()} == {
        "buffer": "marketing",
        "outreach": "sales",
    }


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


def test_a_card_whose_rules_raise_is_still_made_with_no_area(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    person("Priya Shah", "priya@northwind.io", relationship="prospect")
    chat = _chat(fake_openai, rpc)

    def unreadable(_handle: str) -> None:
        raise OSError("the Rolodex couldn't be read")

    monkeypatch.setattr(rolodex_people, "page_for_address", unreadable)

    card = _card(chat, "email.send", _email("priya@northwind.io"))

    assert _card_area(rpc, card) is None
    assert "the Rolodex couldn't be read" in caplog.text


def test_a_card_is_never_seen_before_its_area_is(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    person("Priya Shah", "priya@northwind.io", relationship="prospect")
    chat = _chat(fake_openai, rpc)
    seen: list[tuple[object, ...]] = []
    page_for_address = rolodex_people.page_for_address

    def read_meanwhile(handle: str) -> object:
        with closing(db.connect()) as reader:
            seen.extend(
                reader.execute("SELECT id, area FROM approvals WHERE session_id = ?", (chat,))
            )
        return page_for_address(handle)

    monkeypatch.setattr(rolodex_people, "page_for_address", read_meanwhile)

    card = _card(chat, "email.send", _email("priya@northwind.io"))

    assert seen == [], "another reader saw the card before its area was decided"
    assert _card_area(rpc, card) == "sales"


def test_the_first_rule_that_answers_keeps_the_chat(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    person("Tomas Berg", "tomas@freightco.eu", relationship="vendor")
    from_finance = _chat(fake_openai, rpc, area="finance")
    by_skill = _chat(fake_openai, rpc, ToolCall("Skill", {"name": "prospecting"}))

    to_vendor = _card(from_finance, "email.send", _email("tomas@freightco.eu"))
    also_to_vendor = _card(by_skill, "email.send", _email("tomas@freightco.eu"))

    assert _task_areas(rpc, from_finance) == {"finance"}
    assert _task_areas(rpc, by_skill) == {"sales"}
    assert _card_area(rpc, to_vendor) == "finance", "the area the user chose beats the card's own"
    assert _card_area(rpc, also_to_vendor) == "operations"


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
            _applied(database, key, halvard(order))

    every = rpc.call("financial.summary")
    sales = rpc.call("financial.summary", {"area": "sales"})
    finance = rpc.call("financial.summary", {"area": "finance"})

    assert [figure["amount_cents"] for figure in every["in_play"]] == [148_000_000]
    assert [figure["amount_cents"] for figure in sales["in_play"]] == [74_000_000]
    assert len(sales["outcomes"]) == 1
    assert finance["in_play"] == [] and finance["outcomes"] == []


def test_each_card_in_one_chat_keeps_its_own_area(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    person("Priya Shah", "priya@northwind.io", relationship="prospect")
    chat = _chat(fake_openai, rpc)

    email = _card(chat, "email.send", _email("priya@northwind.io"))
    memo = _card(chat, "finance.write", _MEMO)
    listed = {c["id"]: c["area"] for c in rpc.call("approval.list")["cards"]}

    assert (listed[email], listed[memo]) == ("sales", "finance")
    assert Counter(listed.values()) == {"sales": 1, "finance": 1}
    assert _task_areas(rpc, chat) == {"sales"}, "the chat keeps the area its first card gave it"

    with closing(db.connect()) as database:
        for card_id in (email, memo):
            approvals.start_sending(database, card_id, {}, now=1791558100, by="pressed")
            approvals.finish(database, card_id, "failed", problem="No such connection.")
    done = {r["id"]: r["area"] for r in rpc.call("trail.list")["records"]}

    assert (done[f"card:{email}"], done[f"card:{memo}"]) == ("sales", "finance")


def test_a_card_keeps_its_own_area_in_a_chat_atlas_placed_and_the_users_in_one_they_placed(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    person("Priya Shah", "priya@northwind.io", relationship="prospect")
    placed = _chat(fake_openai, rpc, ToolCall("Skill", {"name": "prospecting"}))
    from_finance = _chat(fake_openai, rpc, area="finance")

    made = {
        (chat, kind): _card(chat, kind, payload)
        for chat in (placed, from_finance)
        for kind, payload in tuple[tuple[CardKind, Json], ...](
            (("email.send", _email("priya@northwind.io")), ("finance.write", _MEMO))
        )
    }
    listed = {c["id"]: c["area"] for c in rpc.call("approval.list")["cards"]}

    assert {key: listed[card] for key, card in made.items()} == {
        (placed, "email.send"): "sales",
        (placed, "finance.write"): "finance",
        (from_finance, "email.send"): "finance",
        (from_finance, "finance.write"): "finance",
    }


def test_a_runs_cards_keep_their_own_areas_on_its_card(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    person("Priya Shah", "priya@northwind.io", relationship="prospect")
    routine = rpc.call(
        "routine.save",
        {
            "name": "Month end",
            "instruction": "Chase Acme and fix my card memos.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]
    fake_openai.reply("Drafted both.")
    task_id = _run(rpc, routine["id"])
    with closing(db.connect()) as database:
        task = tasks.find(database, task_id)
        assert task is not None
        made = [
            _card(task.session_id, "email.send", _email("priya@northwind.io")),
            _card(task.session_id, "finance.write", _MEMO),
        ]
        for card_id in made:
            action_reviews.bind(database, card_id, task)

    deadline = time.monotonic() + HANG_GUARD
    while not (
        listed := [c for c in rpc.call("execution.list")["cards"] if c["task"]["id"] == task_id]
    ):
        assert time.monotonic() < deadline, "the run's card never came to Home"
        time.sleep(0.02)
    shown = rpc.call("execution.get", {"task_id": task_id})["card"]

    for card in (*listed, shown):
        assert {r["id"]: r["area"] for r in card["reviews"]} == dict(
            zip(made, ("sales", "finance"), strict=True)
        )
        assert card["area"] == "sales", "Atlas's work keeps its run's area, its first card's"


def test_a_card_its_own_rules_place_nowhere_takes_its_chats_area(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from_finance = _chat(fake_openai, rpc, area="finance")

    stranger = _card(from_finance, "email.send", _email("new@nobody.io"))
    github = _card(
        from_finance, "tool.action", {"tool": "github_issue", "arguments": {"app": "github"}}
    )

    assert _card_area(rpc, stranger) == _card_area(rpc, github) == "finance"


def test_financial_summary_counts_a_cards_money_in_its_own_area(rpc: Rpc) -> None:
    person("Ingrid Halvard", "ingrid@halvard.no", relationship="prospect")
    with closing(db.connect()) as database:
        sessions.create_session(database, "placed", source="chat", model="test", now=0)
        chat_areas.place(database, "placed", "finance")
        card = approvals.create_card(
            database,
            session_id="placed",
            tool_call_id="quote",
            connection_id=None,
            account="dana@northwind.io",
            kind="email.send",
            payload=_email("ingrid@halvard.no")
            | {"subject": "Halvard quote", "body": f"Ingrid, {QUOTE}"},
            summary="Send Halvard the quote",
            now=1791558000,
        )
        _applied(database, f"approval:{card.id}", halvard("Halvard quote"))

    sales = rpc.call("financial.summary", {"area": "sales"})
    finance = rpc.call("financial.summary", {"area": "finance"})

    assert [figure["amount_cents"] for figure in sales["in_play"]] == [74_000_000]
    assert finance["in_play"] == [] and finance["outcomes"] == []
