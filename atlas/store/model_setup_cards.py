"""Model setup cards: Atlas asking, in a chat, for an image, video or audio model the request
needs. Each waits until the user configures a model for that capability (from the card itself or in
Settings › Models) or says Not now; either settles it once."""

import sqlite3
import uuid
from dataclasses import dataclass
from typing import Literal, cast

from atlas.store import checkpoints, connect_search, tasks
from atlas.store.db import transaction
from atlas.store.lifecycles import MODEL_SETUP_CARDS, TASKS
from atlas.store.lifecycles import ModelSetupCardState as State

type ModelCapability = Literal["image", "video", "audio"]

CAPABILITY_NAMES: dict[ModelCapability, str] = {
    "image": "Image model",
    "video": "Video model",
    "audio": "Audio understanding model",
}


@dataclass(frozen=True)
class ModelSetupCard:
    id: str
    session_id: str
    tool_call_id: str
    capability: ModelCapability
    why: str
    state: State
    asked_at: float
    settled_at: float | None = None
    configured_label: str = ""
    task_id: str | None = None
    instruction_revision: str | None = None

    @property
    def name(self) -> str:
        return CAPABILITY_NAMES[self.capability]


_COLUMNS = (
    "id,session_id,tool_call_id,capability,why,state,asked_at,settled_at,"
    "configured_label,task_id,instruction_revision"
)


@dataclass(frozen=True)
class ModelSetupAsk:
    session_id: str
    tool_call_id: str
    capability: ModelCapability
    why: str
    now: float
    task_id: str | None = None
    instruction_revision: str | None = None


def ask(database: sqlite3.Connection, params: ModelSetupAsk) -> ModelSetupCard:
    """The card a tool call asked for; asking again in the same call keeps the first."""
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO model_setup_cards("
            "id,session_id,tool_call_id,capability,why,asked_at,task_id,instruction_revision"
            ") VALUES(?,?,?,?,?,?,?,?)",
            (
                uuid.uuid4().hex,
                params.session_id,
                params.tool_call_id,
                params.capability,
                params.why,
                params.now,
                params.task_id,
                params.instruction_revision,
            ),
        )
    found = of_call(database, params.session_id, params.tool_call_id)
    assert found is not None
    return found


def find(database: sqlite3.Connection, card_id: str) -> ModelSetupCard | None:
    row = database.execute(
        f"SELECT {_COLUMNS} FROM model_setup_cards WHERE id=?", (card_id,)
    ).fetchone()
    return _card(row) if row else None


def of_call(database: sqlite3.Connection, session_id: str, call_id: str) -> ModelSetupCard | None:
    row = database.execute(
        f"SELECT {_COLUMNS} FROM model_setup_cards WHERE session_id=? AND tool_call_id=?",
        (session_id, call_id),
    ).fetchone()
    return _card(row) if row else None


def of_session(database: sqlite3.Connection, session_id: str) -> list[ModelSetupCard]:
    """The session's Model setup cards, oldest first."""
    return [
        _card(row)
        for row in database.execute(
            f"SELECT {_COLUMNS} FROM model_setup_cards WHERE session_id=? ORDER BY asked_at,rowid",
            (session_id,),
        )
    ]


def waiting_for(database: sqlite3.Connection, capability: ModelCapability) -> list[ModelSetupCard]:
    """Every waiting card asking for `capability`, oldest first."""
    return [
        _card(row)
        for row in database.execute(
            f"SELECT {_COLUMNS} FROM model_setup_cards WHERE state='waiting' AND capability=? "
            "ORDER BY asked_at,rowid",
            (capability,),
        )
    ]


def settle(
    database: sqlite3.Connection,
    card_id: str,
    state: State,
    now: float,
    *,
    configured_label: str = "",
) -> bool:
    """Configured or Not now, once: False when the card no longer waits."""
    sets: dict[str, object] = {"settled_at": now}
    if configured_label:
        sets["configured_label"] = configured_label
    with transaction(database):
        return MODEL_SETUP_CARDS.move(database, card_id, state, sources=("waiting",), sets=sets)


def carry_on_words(capability: ModelCapability, label: str = "") -> str:
    subject = CAPABILITY_NAMES[capability].lower()
    if label:
        return f"I set up the {subject} ({label}): carry on."
    return f"I set up the {subject}: carry on."


def current_request(database: sqlite3.Connection, card: ModelSetupCard) -> tasks.Task | None:
    """Only the original task and unchanged direction can consume this model setup response."""
    if not card.task_id or not card.instruction_revision:
        return None
    task = tasks.find(database, card.task_id)
    current = tasks.current(database, card.session_id)
    if (
        task is None
        or current is None
        or current.id != task.id
        or task.stop_requested
        or task.superseded
        or task.status not in TASKS.group("unfinished")
        or checkpoints.revision(database, task) != card.instruction_revision
    ):
        return None
    latest = database.execute(
        f"SELECT call_id FROM task_steps WHERE task_id=? AND {connect_search.ASKS_THE_USER} "
        "ORDER BY rowid DESC LIMIT 1",
        (task.id,),
    ).fetchone()
    return task if latest and latest[0] == card.tool_call_id else None


def _card(row: tuple[object, ...]) -> ModelSetupCard:
    (
        identifier,
        session,
        call,
        capability,
        why,
        state,
        asked_at,
        settled_at,
        configured_label,
        task_id,
        instruction_revision,
    ) = row
    return ModelSetupCard(
        str(identifier),
        str(session),
        str(call),
        cast(ModelCapability, capability),
        str(why),
        cast(State, state),
        float(cast(float, asked_at)),
        None if settled_at is None else float(cast(float, settled_at)),
        str(configured_label),
        None if task_id is None else str(task_id),
        None if instruction_revision is None else str(instruction_revision),
    )
