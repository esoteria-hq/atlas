"""Storing the user message a run starts or goes on with: the instruction with its new task, an
answer, and what the model reads of them (the time, connections, settled cards' outcomes and the
bounded copy of a long request source)."""

import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

from atlas.config import calendar_timezone
from atlas.harness.approval_outcomes import outcome_lines
from atlas.harness.prompt import Trigger
from atlas.harness.rep_time import api_content, connected_label
from atlas.store import task_directions, task_sources, task_todos, tasks
from atlas.store.approvals import Card, told_in
from atlas.store.connections import list_connections
from atlas.store.sessions import DisplayMetadata, Message, add_message, set_model_text


class RunMessages:
    """The messages of one Agent's runs, whose new tasks `owner` runs."""

    def __init__(self, connection: sqlite3.Connection, owner: str) -> None:
        self._connection, self._owner = connection, owner

    def content(self, text: str, settled: list[Card], now: datetime, zone: ZoneInfo | None) -> str:
        return api_content(
            text,
            now=now,
            zone=zone,
            connected=[connected_label(each) for each in list_connections(self._connection)],
            outcomes=outcome_lines(self._connection, settled),
            calendar_zone=calendar_timezone(),
        )

    def begin_task(
        self,
        session_id: str,
        text: str,
        sent: str,
        settled: list[Card],
        trigger: Trigger,
        toolset: str,
        now: datetime,
        parent_id: str | None,
        delegated: tuple[str | None, str | None, str, bool],
        from_atlas: bool,
        hidden: bool = False,
        *,
        input_kind: task_directions.InputKind = "typed",
    ) -> tasks.Task:
        """Store the user's instruction, preceding outcomes and new task authority together;
        words from Atlas itself grant no authority. `delegated`: a Subagent's delegation key,
        type and title, and whether it is readonly."""
        message = Message(
            "user",
            text,
            api_content=sent,
            display_metadata=DisplayMetadata(from_atlas=from_atlas, hidden=hidden),
        )
        message_id = add_message(self._connection, session_id, message, now=now.timestamp())
        told_in(self._connection, settled, message_id)
        task = tasks.begin(
            self._connection,
            session_id=session_id,
            message_id=message_id,
            instruction=text,
            trigger=trigger,
            toolset=toolset,
            owner=self._owner,
            now=now.timestamp(),
            parent_id=parent_id,
            delegation_key=delegated[0],
            subagent_type=delegated[1],
            description=delegated[2],
            readonly=delegated[3],
        )
        if parent_id is None:
            if not from_atlas:
                task_directions.add_authority(
                    self._connection, task.id, text, now=now.timestamp(), input_kind=input_kind
                )
            task_todos.continue_list(self._connection, task, now=now.timestamp())
        return task

    def record_answer(
        self,
        task: tasks.Task,
        text: str,
        told: str | None,
        now: datetime,
        authority: str | None = None,
        input_kind: task_directions.InputKind = "typed",
    ) -> int:
        task_directions.add_authority(
            self._connection, task.id, authority or text, now=now.timestamp(), input_kind=input_kind
        )
        return add_message(
            self._connection,
            task.session_id,
            Message("user", text, api_content=told),
            now=now.timestamp(),
            task_id=task.id,
        )

    def retain_source(
        self,
        task: tasks.Task,
        message_id: int,
        text: str,
        model_text: str | None,
        settled: list[Card],
        now: datetime,
        zone: ZoneInfo | None,
    ) -> None:
        if model_text is None:
            return
        retained = task_sources.bounded(
            self._connection, task, "request source", model_text, now=now.timestamp()
        )
        if retained == model_text:
            return
        # The model text holds the user's words (its saved whole has all of them, the bounded
        # copy their start); only words it doesn't hold go ahead of it.
        read = retained if text in model_text else text + "\n\n" + retained
        set_model_text(self._connection, message_id, self.content(read, settled, now, zone))
