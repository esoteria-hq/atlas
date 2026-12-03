"""A routine's description: what it does said to the user, the only words the app shows of it
besides its name and timing, apart from the instruction its runs follow
(.scratch/verification-2026-11-03/issues/73-routine-cards-in-the-users-words.md). Atlas writes it
when it saves a routine, again with each changed instruction, and the side model writes one once
for a routine that has none."""

import json
from collections.abc import Iterator
from contextlib import closing
from typing import Any

import pytest

from atlas import config
from atlas.api import brief_execution, routine_descriptions
from atlas.harness import routine_reading
from atlas.store import routine_descriptions as waiting_descriptions
from atlas.store import routines
from atlas.store.db import connect
from atlas.store.routine_descriptions import MOST_TRIES
from atlas.store.usage import calls_of
from tests.api.loop_passes import Passes
from tests.api.routine_tool_calls import READ_THE_SKILL
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.side_calls import is_routine_description_call, routine_reading_reply
from tests.waits import until

DIGEST = (
    "Go through the unread mail in Rowan's Gmail inbox and pick out the messages from real "
    "people. Summarise each in one line. Results go to Rowan; when there is nothing new, say "
    "nothing."
)
DESCRIBED = (
    "Picks out the unread emails from real people in your Gmail and sums each up in a line. "
    "Stays quiet when there's nothing new."
)
# The side model never answers this one's description (the fake refuses an unscripted call).
STUCK = "Every morning check the Acme renewal and tell Rowan where it stands."
PIPELINE = {
    "name": "Monday pipeline",
    "prompt": "Review Rowan's pipeline for deals gone quiet and tell Rowan which; say nothing "
    "when nothing moved.",
    "description": "Finds the deals that went quiet in your pipeline. Stays quiet when none did.",
    "schedule": "0 9 * * 1",
}


def _listed(rpc: Rpc) -> dict[str, dict[str, Any]]:
    return {r["id"]: r for r in rpc.call("routine.list", {"include_deleted": True})["routines"]}


def _save(database: Any, routine_id: str, instruction: str) -> None:
    routines.save(
        database,
        routine_id=routine_id,
        name=routine_id.title(),
        instruction=instruction,
        schedule="0 9 * * *",
        timezone="UTC",
        enabled=True,
        next_at=1_900_000_000.0,
        now=0,
        trigger_json=json.dumps({"kind": "schedule", "cron": "0 9 * * *"}),
    )


@pytest.fixture
def saved_without_one(fake_openai: FakeOpenAI) -> Iterator[None]:
    """Routines saved before routines had descriptions: a digest, a check whose description the
    side model never writes, a deleted routine and the built-in briefs."""
    with closing(connect()) as database:
        brief_execution.ensure(database, 0)
        _save(database, "digest", DIGEST)
        _save(database, "stuck", STUCK)
        _save(database, "gone", "An old routine the user deleted.")
        database.execute("UPDATE routines SET deleted=1 WHERE id='gone'")
    fake_openai.reply(
        json.dumps({"description": DESCRIBED}),
        when=lambda body: is_routine_description_call(body) and DIGEST in json.dumps(body["input"]),
    )
    yield


@pytest.fixture
def app_options(saved_without_one: None, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The engine starts on routines with no description, looking for them often."""
    monkeypatch.setattr(routine_descriptions, "LOOK_EVERY", 0.05)
    return {"run_briefs": False}


def _descriptions(fake_openai: FakeOpenAI) -> list[dict[str, Any]]:
    return [body for body in fake_openai.side_requests if is_routine_description_call(body)]


def test_a_routine_saved_without_one_gets_its_description_written_once_from_its_instruction(
    rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    digest = until(lambda: (r := _listed(rpc)["digest"])["description"] and r)

    assert digest["description"] == DESCRIBED
    # The instruction its runs follow stays as it was, and so does the routine's revision.
    assert (digest["instruction"], digest["revision"]) == (DIGEST, 1)
    asked = next(body for body in _descriptions(fake_openai) if DIGEST in json.dumps(body["input"]))
    assert asked["text"]["format"]["name"] == "routine_description"
    with closing(connect()) as database:
        assert calls_of(database, "routine_rewrite")
    passes = Passes(monkeypatch, "atlas.api.routine_descriptions.describe_waiting")
    passes.wait()
    after = _listed(rpc)
    assert sum(DIGEST in json.dumps(body["input"]) for body in _descriptions(fake_openai)) == 1
    # Built-in briefs keep their own words, and a deleted routine is left as it is.
    assert all(r["description"] is None for k, r in after.items() if k.startswith("brief:"))
    assert after["gone"]["description"] is None
    assert not any("deleted" in json.dumps(body["input"]) for body in _descriptions(fake_openai))


def test_a_routine_whose_description_keeps_failing_is_tried_no_more_and_shows_none(
    rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    def tries() -> int:
        return sum(STUCK in json.dumps(body["input"]) for body in _descriptions(fake_openai))

    until(lambda: tries() == MOST_TRIES)
    passes = Passes(monkeypatch, "atlas.api.routine_descriptions.describe_waiting")

    passes.wait()

    stuck = _listed(rpc)["stuck"]
    assert tries() == MOST_TRIES
    assert (stuck["description"], stuck["instruction"]) == (None, STUCK)


def test_a_description_written_from_an_instruction_since_changed_is_not_kept(
    rpc: Rpc,
) -> None:
    with closing(connect()) as database:
        before = routines.find(database, "stuck")
        assert before is not None
        _save(database, "stuck", "Every morning check the Acme and Globex renewals.")

        kept = waiting_descriptions.written(database, "stuck", before.revision, "Old words.")

        assert kept is False
        after = routines.find(database, "stuck")
        assert after is not None and after.description is None


def results(fake_openai: FakeOpenAI, tool: str) -> list[dict[str, Any]]:
    """What each call of `tool` answered the model, in the order it was called."""
    calls: dict[str, str] = {}
    answered: dict[str, dict[str, Any]] = {}
    for request in fake_openai.requests:
        for part in request["input"]:
            if part.get("type") == "function_call" and part["name"] == tool:
                calls[part["call_id"]] = part["name"]
            if part.get("type") == "function_call_output" and part["call_id"] in calls:
                answered[part["call_id"]] = json.loads(part["output"])
    return [answered[call_id] for call_id in calls if call_id in answered]


def chat(rpc: Rpc, words: str) -> str:
    session = str(rpc.call("session.create")["session_id"])
    rpc.submit(session, words)
    return session


def test_atlas_saves_the_description_with_the_routine_and_writes_both_again_on_an_edit(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "create", **PIPELINE}))
    fake_openai.reply("Saved.")
    session = chat(rpc, "Every Monday at 9 review my pipeline")
    [saved] = [r for r in _listed(rpc).values() if r["name"] == "Monday pipeline"]
    assert (saved["description"], saved["instruction"]) == (
        PIPELINE["description"],
        PIPELINE["prompt"],
    )

    changed = "Review Rowan's pipeline for deals gone quiet or due to close; tell Rowan which."
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall(
            "UpdateRoutine",
            {
                "action": "update",
                "id": saved["id"],
                "prompt": changed,
                "description": "Finds the deals in your pipeline that went quiet or are due "
                "to close.",
            },
        )
    )
    # A rename leaves the description as it is: the instruction it describes stayed.
    fake_openai.reply(
        ToolCall("UpdateRoutine", {"action": "update", "id": saved["id"], "name": "Pipeline"})
    )
    # A changed instruction given no description clears the one that described the old one.
    fake_openai.reply(
        ToolCall(
            "UpdateRoutine",
            {"action": "update", "id": saved["id"], "prompt": "Review Rowan's pipeline."},
        )
    )
    fake_openai.reply("Changed.")
    rpc.submit(session, "Also deals due to close, and call it Pipeline")

    updates = results(fake_openai, "UpdateRoutine")[-3:]
    assert [u["routine"]["description"] for u in updates] == [
        "Finds the deals in your pipeline that went quiet or are due to close.",
        "Finds the deals in your pipeline that went quiet or are due to close.",
        None,
    ]
    after = _listed(rpc)[saved["id"]]
    assert (after["instruction"], after["description"]) == ("Review Rowan's pipeline.", None)


def test_the_routines_page_saves_its_description_and_an_edit_reads_from_the_saved_routine(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    saved = rpc.call(
        "routine.save",
        {
            "name": "Unread digest",
            "instruction": DIGEST,
            "description": DESCRIBED,
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1-5"},
        },
    )["routine"]
    assert saved["description"] == DESCRIBED
    fake_openai.reply(
        routine_reading_reply(
            name="Unread digest",
            description="Picks out the unread emails from real people in your Gmail and Outlook.",
            task=DIGEST.replace("Gmail inbox", "Gmail and Outlook inboxes"),
            schedule="0 9 * * 1-5",
            schedule_said="Every weekday at 9 am",
        ),
        when=lambda body: prompt_sent(body).startswith(routine_reading.INSTRUCTIONS),
    )

    read = rpc.call(
        "routine.read",
        {
            "sentence": "Every weekday at 9 am, picks out the unread emails from real people in "
            "your Gmail and Outlook",
            "routine_id": saved["id"],
        },
    )

    [asked] = [
        body
        for body in fake_openai.side_requests
        if prompt_sent(body).startswith(routine_reading.INSTRUCTIONS)
    ]
    editing = json.loads(asked["input"][0]["content"])["editing"]
    assert editing == {"name": "Unread digest", "instruction": DIGEST, "description": DESCRIBED}
    assert read["description"].endswith("Gmail and Outlook.")
    assert "Outlook inboxes" in read["task"]


def test_each_run_is_shown_in_its_own_words_its_card_heading_and_what_it_delivered(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("Three deals went quiet: Acme, Globex and Initech.")
    saved = rpc.call(
        "routine.save",
        {
            "name": "Quiet deals",
            "instruction": "Find Rowan's deals that went quiet and tell Rowan which.",
            "description": "Finds the deals that went quiet.",
            "trigger": {"kind": "schedule", "cron": "0 8 * * 1-5"},
        },
    )["routine"]
    task_id = rpc.call("routine.run", {"routine_id": saved["id"]})["task_id"]
    ran = until(lambda: (r := _listed(rpc)[saved["id"]])["runs"][0]["status"] == "completed" and r)

    # A card that still has only the routine's name gives no heading; its words are the result.
    assert ran["run_words"][task_id] == {
        "heading": None,
        "text": "Three deals went quiet: Acme, Globex and Initech.",
        "cut": False,
    }
    with closing(connect()) as database, database:
        database.execute(
            "UPDATE execution_cards SET title=?,communication=? WHERE task_id=?",
            ("3 deals went quiet", "Acme, Globex and Initech have gone quiet.", task_id),
        )
    assert _listed(rpc)[saved["id"]]["run_words"][task_id] == {
        "heading": "3 deals went quiet",
        "text": "Acme, Globex and Initech have gone quiet.",
        "cut": False,
    }


@pytest.fixture
def allowance_used_up() -> None:
    """The free week's Model allowance used up before the engine starts."""
    config.save_model_allowance(used_up=True)


def test_a_pass_nobody_could_call_the_model_on_is_no_try_and_the_description_comes_after(
    allowance_used_up: None, rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    passes = Passes(monkeypatch, "atlas.api.routine_descriptions.describe_waiting")
    until(lambda: passes.count > MOST_TRIES)

    config.save_model_allowance(used_up=False)

    digest = until(lambda: (r := _listed(rpc)["digest"])["description"] and r)
    assert digest["description"] == DESCRIBED
