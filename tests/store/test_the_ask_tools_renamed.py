"""Stored data that named the ask tools by their old names (`ask_rep`, `browser_ask_rep`) reads
back with the new ones (`ask_user`, `browser_ask_user`) after the migration: each session's pinned
tools and catalog, a transcript's calls (a bridged call's target too) and results, the steps a
waiting question is read from, and what routines, their cards, proposals and checkpoints list.
Words that only contain the old name ("task_report") are left alone, and a routine whose listed
tools were renamed keeps its memory."""

import json
import re
import sqlite3
from contextlib import closing

from atlas.store import db, routine_memory, routines, tasks
from atlas.store.frozen_prompts import (
    freeze_tool_catalog,
    freeze_tools,
    frozen_tool_catalog,
    frozen_tools,
)
from atlas.store.sessions import Message, ToolCall, active_history, add_message, create_session

MIGRATION = db.MIGRATIONS / "202610161803_the_ask_tools_are_named_for_the_user.sql"
OLD = re.compile(r"\b(?:browser_)?ask_rep\b")


def _tool(name: str, description: str = "A tool.") -> dict[str, object]:
    return {"type": "function", "name": name, "description": description, "parameters": {}}


def _pinned(connection: sqlite3.Connection, session_id: str) -> None:
    create_session(connection, session_id, source="chat", model="gpt-6-luna", now=1.0)
    freeze_tools(
        connection,
        session_id,
        [_tool("ask_rep"), _tool("memory"), _tool("tool_search")],
    )
    freeze_tool_catalog(
        connection,
        session_id,
        [_tool("ask_rep"), _tool("browser_ask_rep", "Hand over (see ask_rep)."), _tool("memory")],
    )


def _names(tools: list[dict[str, object]]) -> list[object]:
    return [tool["name"] for tool in tools]


def test_pinned_tools_and_catalogs_name_the_new_tools_in_every_session_sharing_them() -> None:
    with closing(db.connect()) as connection:
        _pinned(connection, "first")
        _pinned(connection, "second")
        connection.executescript(MIGRATION.read_text())
        pinned = {
            session: (frozen_tools(connection, session), frozen_tool_catalog(connection, session))
            for session in ("first", "second")
        }
        (left,) = connection.execute(
            "SELECT count(*) FROM frozen_texts WHERE text LIKE '%ask_rep%'"
        ).fetchone()

    for tools, catalog in pinned.values():
        assert _names(tools) == ["ask_user", "memory", "tool_search"]
        assert _names(catalog) == ["ask_user", "browser_ask_user", "memory"]
        assert catalog[1]["description"] == "Hand over (see ask_user)."
    assert left == 0


def test_a_transcripts_calls_and_results_and_a_waiting_question_name_the_new_tools() -> None:
    questions = json.dumps({"questions": [{"question": "Which Acme?"}]})
    bridged = json.dumps({"name": "browser_ask_rep", "arguments": {"reason": "Sign in"}})
    with closing(db.connect()) as connection:
        create_session(connection, "old", source="chat", model="gpt-6-luna", now=1.0)
        add_message(connection, "old", Message("user", "Open task_report.pdf"), now=1.0)
        add_message(
            connection,
            "old",
            Message(
                "assistant",
                "Asking with ask_rep.",
                tool_calls=[
                    ToolCall("c1", "ask_rep", questions),
                    ToolCall("c2", "tool_call", bridged),
                ],
            ),
            now=2.0,
        )
        add_message(
            connection,
            "old",
            Message("tool", '{"message": "Asked."}', tool_call_id="c1", tool_name="ask_rep"),
            now=3.0,
        )
        add_message(
            connection,
            "old",
            Message(
                "tool",
                '{"tools": [{"name": "browser_ask_rep"}], "note": "see task_report"}',
                tool_call_id="c2",
                tool_name="tool_call",
            ),
            now=4.0,
        )
        task = tasks.begin(
            connection,
            session_id="old",
            message_id=1,
            instruction="Which Acme?",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=1.0,
        )
        connection.execute(
            "INSERT INTO task_steps VALUES(?,?,?,?,'completed',?)",
            (task.id, "c1", "ask_rep", questions, '{"message": "Asked."}'),
        )
        connection.commit()
        connection.executescript(MIGRATION.read_text())
        history = active_history(connection, "old")
        steps = connection.execute(
            "SELECT name FROM task_steps WHERE task_id=?", (task.id,)
        ).fetchall()

    user, assistant, asked, found = (stored.message for stored in history)
    assert user.content == "Open task_report.pdf"
    assert assistant.content == "Asking with ask_user."
    assert [call.name for call in assistant.tool_calls] == ["ask_user", "tool_call"]
    assert json.loads(assistant.tool_calls[1].arguments)["name"] == "browser_ask_user"
    assert assistant.tool_calls[0].arguments == questions
    assert asked.tool_name == "ask_user"
    assert json.loads(found.content) == {
        "tools": [{"name": "browser_ask_user"}],
        "note": "see task_report",
    }
    assert steps == [("ask_user",)]


def test_what_routines_cards_proposals_and_checkpoints_list_names_the_new_tools() -> None:
    listed = json.dumps({"tools": ["browser_ask_rep", "SearchEmailThreads"]})
    defined = {"instruction": "Weekly", "requirements": json.loads(listed)}
    with closing(db.connect()) as connection:
        create_session(connection, "run", source="job", model="gpt-6-luna", now=1.0)
        task = tasks.begin(
            connection,
            session_id="run",
            message_id=1,
            instruction="Weekly",
            trigger="job",
            toolset="routine",
            owner="test",
            now=1.0,
        )
        tasks.finish(connection, task, "completed", now=2.0, result="Last week's list")
        connection.execute(
            "INSERT INTO routines(id,name,instruction,schedule,timezone,created_at,"
            "requirements_json) VALUES('r1','Weekly','Weekly','0 9 * * 1','UTC',1,?)",
            (listed,),
        )
        connection.execute(
            "INSERT INTO routine_automation(routine_id,subject,reason,goal,scope_json,match_key)"
            " VALUES('r1','Acme','asked','done',?, 'k')",
            (json.dumps({"allowed_tools": ["ask_rep", "memory"]}),),
        )
        connection.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,definition_json,"
            "memory_scope) VALUES(?,'r1','Weekly',1,?,'old')",
            (task.id, json.dumps(defined)),
        )
        connection.execute(
            "INSERT INTO routine_memory(routine_id,scope,previous_result,previous_task_id)"
            " VALUES('r1','old','Last week''s list',?)",
            (task.id,),
        )
        connection.execute(
            "INSERT INTO routine_proposals(id,definition,state,created_at)"
            " VALUES('p1',?,'pending',1)",
            (listed,),
        )
        connection.execute(
            "INSERT INTO task_checkpoints VALUES(?,1,'r','c','Asked with ask_rep; waiting.',1)",
            (task.id,),
        )
        connection.commit()
        connection.executescript(MIGRATION.read_text())
        stored = [
            *connection.execute("SELECT requirements_json FROM routines WHERE id='r1'"),
            *connection.execute("SELECT scope_json FROM routine_automation WHERE routine_id='r1'"),
            *connection.execute("SELECT definition_json FROM execution_cards"),
            *connection.execute("SELECT definition FROM routine_proposals"),
            *connection.execute("SELECT body FROM task_checkpoints"),
        ]
        routine = routines.find(connection, "r1")
        assert routine is not None
        routine_memory.ensure(connection, "r1", routines.memory_scope(connection, routine))
        remembered = routine_memory.read(connection, "r1")

    routine, scope, card, proposal, checkpoint = (row[0] for row in stored)
    assert json.loads(routine)["tools"] == ["browser_ask_user", "SearchEmailThreads"]
    assert json.loads(scope)["allowed_tools"] == ["ask_user", "memory"]
    assert json.loads(card)["requirements"]["tools"] == ["browser_ask_user", "SearchEmailThreads"]
    assert json.loads(proposal)["tools"] == ["browser_ask_user", "SearchEmailThreads"]
    assert checkpoint == "Asked with ask_user; waiting."
    assert not any(OLD.search(text) for text in (routine, scope, card, proposal, checkpoint))
    # The renamed definition is a new memory key, under which the routine keeps its memory.
    assert remembered["previous_result"] == "Last week's list"
