"""An Atlas card's about line: where the work it shows came from."""

import json
import sqlite3
import uuid
from contextlib import closing

from atlas.api import card_about
from atlas.store import connections, execution_cards, observations, sessions, tasks
from atlas.store.db import connect

NOW = 1792486000.0


def test_a_card_a_meeting_started_is_about_that_meeting() -> None:
    with closing(connect()) as database:
        observation = observations.Observation(
            source="atlas.meeting",
            connection_id="local",
            resource="m1",
            version="write-up:1",
            occurred_at=NOW,
            context={"event": "meeting.write_up.ready", "meeting": {"title": "Acme renewal call"}},
        )
        receipt = observations.receive(database, observation, NOW)
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="job", model="test", now=NOW)
        task = tasks.begin(
            database,
            session_id=session,
            message_id=1,
            instruction="A meeting to follow up",
            trigger="event",
            toolset="wake_up",
            owner="runner",
            now=NOW,
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id) VALUES(?,NULL,?,?,?,?)",
            (task.id, "A meeting to follow up", NOW, "event", receipt.id),
        )
        card = execution_cards.find(database, task.id)
        assert card is not None

        about = card_about.about(database, card)

        assert about.routine is None
        assert about.item is not None
        assert (about.item.title, about.item.link) == ("Acme renewal call", None)
        assert json.loads(about.model_dump_json())["item"]["app"] == "Calendar"


def _card(database: sqlite3.Connection, origin_kind: str, origin_id: str) -> execution_cards.Card:
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="job", model="test", now=NOW)
    task = tasks.begin(
        database,
        session_id=session,
        message_id=1,
        instruction="Atlas's work",
        trigger="event",
        toolset="proactive",
        owner="runner",
        now=NOW,
    )
    database.execute(
        "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
        "origin_id) VALUES(?,NULL,?,?,?,?)",
        (task.id, "Atlas's work", NOW, origin_kind, origin_id),
    )
    card = execution_cards.find(database, task.id)
    assert card is not None
    return card


def test_a_connections_card_is_about_its_app_by_name() -> None:
    with closing(connect()) as database:
        account = connections.save_connection(
            database, provider="hubspot", address="rep@acme.com", name="Rep", scopes=(), now=NOW
        )

        about = card_about.about(database, _card(database, "connection", account.id))

        assert about.item is not None
        assert (about.item.app, about.item.ref, about.item.link) == ("HubSpot", None, None)
