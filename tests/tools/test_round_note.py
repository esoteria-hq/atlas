"""A round's note is kept with the apps its first message listed: one it names that wasn't listed
is left out with a warning naming it, never the whole note refused."""

import json
from contextlib import closing

from atlas.memory.store import MemoryStore
from atlas.store import last_looked, rounds, sessions, tasks
from atlas.store.db import connect
from atlas.tools.registry import ToolContext
from atlas.tools.round_note import round_note
from atlas.tools.tool_context import RunContext

LISTED = [("conn-linear", "Linear"), ("conn-hubspot", "HubSpot")]


def test_a_note_naming_an_app_the_round_didnt_list_is_kept_without_it() -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "round", source="round", model="model", now=10.0)
        message = sessions.add_message(
            database, "round", sessions.Message("user", "The round."), now=10.0
        )
        task = tasks.begin(
            database,
            session_id="round",
            message_id=message,
            instruction="The round.",
            trigger="round",
            toolset="round",
            owner="atlas",
            now=10.0,
        )
        rounds.record(database, "slot-9", 9.0, task.id, 10.0, LISTED)
        tasks.start_step(
            database,
            task,
            "call-linear",
            "FetchConnectedActivity",
            json.dumps({"connection_id": "conn-linear"}),
        )
        tasks.complete_step(database, task, "call-linear", json.dumps({"items": []}))
        database.commit()
        context = ToolContext("round", MemoryStore(), database, run_state=RunContext(task=task))
        apps = [
            {"connection_id": "conn-linear", "product": "Linear"},
            {"connection_id": "conn-gmail", "product": "Gmail"},
        ]

        result = json.loads(round_note({"note": "Went over Linear.", "apps": apps}, context))

        assert result["noted"] is True
        assert result["warning"] == (
            "Left out of the round's apps, not in your first message's list: Gmail (conn-gmail)."
        )
        found = rounds.of_task(database, task.id)
        assert found is not None and found.note == "Went over Linear."
        looks = last_looked.every(database)
        assert looks[("conn-linear", "Linear")].round_at == 10.0
        assert ("conn-gmail", "Gmail") not in looks


def test_a_note_naming_a_listed_app_with_no_completed_read_skips_last_looked() -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "round", source="round", model="model", now=10.0)
        message = sessions.add_message(
            database, "round", sessions.Message("user", "The round."), now=10.0
        )
        task = tasks.begin(
            database,
            session_id="round",
            message_id=message,
            instruction="The round.",
            trigger="round",
            toolset="round",
            owner="atlas",
            now=10.0,
        )
        rounds.record(database, "slot-9", 9.0, task.id, 10.0, LISTED)
        database.commit()
        context = ToolContext("round", MemoryStore(), database, run_state=RunContext(task=task))
        apps = [{"connection_id": "conn-linear", "product": "Linear"}]

        result = json.loads(round_note({"note": "Skipped Linear.", "apps": apps}, context))

        assert result["noted"] is True
        assert result["warning"] == (
            "Not marked as looked because no read tool succeeded for them in this round: "
            "Linear (conn-linear)."
        )
        assert ("conn-linear", "Linear") not in last_looked.every(database)
