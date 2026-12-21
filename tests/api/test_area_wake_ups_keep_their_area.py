"""A Wake-up for an area's work is that area's from its start, so what it asks the user shows on the
area's page as well as Needs you: one the round starts for an area's Tune check, and one an Open
item's Next check starts for an item of an area's work. Atlas places it (`area_from` 'atlas')."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from atlas import config, paths
from atlas.store import chat_areas, heartbeat_file, open_items
from atlas.store.db import connect, transaction
from tests.api.open_item_cards import an_open_item
from tests.api.open_item_steps import into_an_ask_box, perform
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent
from tests.waits import until

QUESTION = "Should Atlas answer Fieldline's price cut?"
CHECK = "This run follows up Open item"


@pytest.fixture(autouse=True)
def round_hours() -> None:
    paths.config_file().write_text(
        "proactivity:\n  rounds:\n    day_start_hour: 8\n    day_end_hour: 20\n"
    )


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(3))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rounds"}}


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, 9, hour, minute, tzinfo=UTC)


def is_round(body: dict[str, Any]) -> bool:
    return "# Doing rounds" in prompt_sent(body)


def is_wake_up(body: dict[str, Any]) -> bool:
    return "## Looking into a change" in prompt_sent(body) and not is_round(body)


def is_check(body: dict[str, Any]) -> bool:
    return CHECK in str(conversation(body)[0]["content"])


def asks(item: str) -> ToolCall:
    return ToolCall(
        "AskUserQuestion",
        {"open_item": item, "questions": [{"question": QUESTION, "options": ["Yes", "No"]}]},
    )


def asked(rpc: Rpc) -> list[dict[str, Any]]:
    """The cards on Needs you asking `QUESTION`, once one does."""
    return until(lambda: [c for c in rpc.call("execution.list")["cards"] if c["title"] == QUESTION])


def placed(task_id: str) -> tuple[str | None, str | None]:
    with closing(connect()) as database:
        return database.execute(
            "SELECT s.area, s.area_from FROM tasks t JOIN sessions s ON s.id = t.session_id "
            "WHERE t.id = ?",
            (task_id,),
        ).fetchone()


def tune_round(item: str, area: str = "marketing") -> list[ToolCall]:
    why = "Their Marketing area's check found Fieldline cut its Pro price."
    return [
        ToolCall("StartWakeUp", {"open_item": item, "why": why, "sources": [], "area": area}),
        ToolCall("WriteRoundNote", {"note": "Started Fieldline's."}),
    ]


def test_a_tune_checks_question_shows_on_its_areas_page(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    heartbeat_file.add("Watch Fieldline's pricing page", "marketing")
    item = an_open_item("fieldline-pricing", "Fieldline's pricing page changed.")
    for call in tune_round(item):
        fake_openai.reply(call, when=is_round)
    fake_openai.reply(asks(item), when=is_wake_up)

    clock.now = at(9)

    [card] = asked(rpc)
    assert card["area"] == "marketing"
    assert placed(card["id"]) == ("marketing", "atlas")


def test_a_round_naming_an_area_with_no_tune_check_starts_without_an_area(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    heartbeat_file.add("Watch Fieldline's pricing page", "marketing")
    item = an_open_item("fieldline-pricing", "Fieldline's pricing page changed.")
    for call in tune_round(item, area="sales"):
        fake_openai.reply(call, when=is_round)
    fake_openai.reply(asks(item), when=is_wake_up)

    clock.now = at(9)

    [card] = asked(rpc)
    assert card["area"] is None
    assert placed(card["id"]) == (None, None)


def test_a_round_naming_no_work_area_is_refused(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    heartbeat_file.add("Watch Fieldline's pricing page", "marketing")
    item = an_open_item("fieldline-pricing", "Fieldline's pricing page changed.")
    for call in tune_round(item, area="legal"):
        fake_openai.reply(call, when=is_round)

    clock.now = at(9)

    [said] = until(
        lambda: [
            _said(body, "legal")
            for body in fake_openai.requests
            if is_round(body) and _said(body, "legal")
        ]
    )
    assert "'legal' is not a work area" in said


def test_a_round_omitting_area_defaults_to_none_and_starts_wake_up(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    heartbeat_file.add("Watch Fieldline's pricing page", "marketing")
    item = an_open_item("fieldline-pricing", "Fieldline's pricing page changed.")
    why = "Their Marketing area's check found Fieldline cut its Pro price."
    fake_openai.reply(
        ToolCall("StartWakeUp", {"open_item": item, "why": why, "sources": []}), when=is_round
    )
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Started Fieldline's."}), when=is_round)
    fake_openai.reply(asks(item), when=is_wake_up)

    clock.now = at(9)

    [card] = asked(rpc)
    assert card["area"] is None
    assert placed(card["id"]) == (None, None)
    [schema] = [
        tool["parameters"]
        for tool in next(body for body in fake_openai.requests if is_round(body))["tools"]
        if tool.get("name") == "StartWakeUp"
    ]
    assert "area" not in schema.get("required", [])
    assert schema["properties"]["area"]["enum"][-1] == "none"


def _said(body: dict[str, Any], word: str = "Tune") -> str:
    return next(
        (
            str(part["output"])
            for part in body.get("input", [])
            if part.get("type") == "function_call_output" and word in str(part["output"])
        ),
        "",
    )


def test_a_next_check_on_a_tune_checks_item_asks_on_its_areas_page(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    heartbeat_file.add("Watch Fieldline's pricing page", "marketing")
    item = an_open_item("fieldline-pricing", "Fieldline's pricing page changed.")
    for call in tune_round(item):
        fake_openai.reply(call, when=is_round)
    fake_openai.reply("Nothing for the user yet.", when=is_wake_up)
    clock.now = at(9)
    until(lambda: any(is_wake_up(body) for body in fake_openai.requests))
    due_at(item, at(9, 30))
    fake_openai.reply(asks(item), when=is_check)

    clock.now = at(9, 35)

    [card] = asked(rpc)
    assert card["area"] == "marketing"
    assert placed(card["id"]) == ("marketing", "atlas")


def test_a_next_check_on_an_item_of_an_areas_chat_asks_on_its_areas_page(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session = rpc.call("session.create", {"area": "marketing"})["session_id"]
    added = {
        "action": "add",
        "goal_key": "fieldline-pricing",
        "text": "Fieldline's pricing page may change this week.",
        "done_when": "Fieldline's new prices are known.",
        "next": "Look at Fieldline's pricing page.",
        "waiting_on": "them",
        "check_at": at(9).timestamp(),
        "check_reason": "Fieldline said its prices change today",
        "evidence": "The user asked to watch Fieldline's prices.",
    }
    item = str(perform(fake_openai, rpc, session, added)["item"]["id"])
    into_an_ask_box(session)
    fake_openai.reply(asks(item), when=is_check)

    clock.now = at(9, 5)

    [card] = asked(rpc)
    assert card["area"] == "marketing"
    assert placed(card["id"]) == ("marketing", "atlas")


def test_a_next_check_on_an_item_the_round_wrote_asks_on_the_tune_checks_areas_page(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    heartbeat_file.add("Watch Fieldline's pricing page", "marketing")
    item = an_open_item("fieldline-pricing", "Fieldline's pricing page changed.")
    for call in tune_round(item):
        fake_openai.reply(call, when=is_round)
    fake_openai.reply("Nothing for the user yet.", when=is_wake_up)
    clock.now = at(9)
    until(lambda: any(is_wake_up(body) for body in fake_openai.requests))
    written_by_the_round_in_sales(item)
    due_at(item, at(9, 30))
    fake_openai.reply(asks(item), when=is_check)

    clock.now = at(9, 35)

    [card] = asked(rpc)
    assert card["area"] == "marketing"
    assert placed(card["id"]) == ("marketing", "atlas")


def written_by_the_round_in_sales(item: str) -> None:
    """The round wrote `item`, and its chat took Sales from a skill or card it ran into."""
    with closing(connect()) as database:
        task, chat = database.execute(
            "SELECT id, session_id FROM tasks WHERE trigger = 'round' AND parent_id IS NULL"
        ).fetchone()
        with transaction(database):
            database.execute("UPDATE open_items SET origin_task_id = ? WHERE id = ?", (task, item))
        chat_areas.place(database, chat, "sales")


def due_at(item: str, moment: datetime) -> None:
    with closing(connect()) as database:
        found = open_items.get(database, item)
        assert found is not None
        open_items.change(
            database,
            item,
            found.revision,
            {"check_at": moment.timestamp()},
            evidence="Fieldline said its prices change at 09:30.",
            task_id="",
            now=(moment - timedelta(minutes=20)).timestamp(),
        )
