"""Build and wrap a top-level or subagent run's event stream for `Agent.run`."""

from __future__ import annotations

import sqlite3
from collections.abc import AsyncGenerator, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from atlas.config import ReasoningSummary
from atlas.harness import (
    frozen_prompt,
    model_transports,
    sent_pictures,
    session_fork,
    task_authority,
)
from atlas.harness.compression import Compressor
from atlas.harness.control import RunControl
from atlas.harness.events import RunEvent
from atlas.harness.loop import RunContext, ToolAnswers, run_turns
from atlas.harness.openai_transport import OpenAITransport
from atlas.harness.own_model import TransportContext
from atlas.harness.subagent_routing import TurnRouter
from atlas.harness.warm_chat_sessions import WarmChatPool
from atlas.pictures import Picture
from atlas.store import tasks
from atlas.store.sessions import ChatOptions, JsonObject
from atlas.tools.registry import ToolContext, Transcriber


@dataclass(frozen=True)
class TurnInputs:
    """Everything needed to open `run_turns` for one admitted task."""

    task: tasks.Task
    control: RunControl
    pinned: tuple[str, list[JsonObject], list[JsonObject], bool]
    zone: ZoneInfo | None
    pictures: tuple[int, Sequence[Picture]]
    answer_filter: Callable[[str], str] | None
    model: str
    chat_options: ChatOptions | None
    new_task: bool


@dataclass(frozen=True)
class TurnServices:
    """Shared engine collaborators owned by `Agent` for opening one turn stream."""

    connection: sqlite3.Connection
    profile: str
    clock: Callable[[], datetime]
    routing: TurnRouter
    default_summary: ReasoningSummary
    compressor: Compressor
    warm_chats: WarmChatPool
    transcriber: Transcriber | None
    tool_answers: ToolAnswers | None
    transport_for: Callable[[str, str | None], OpenAITransport]
    tool_context: Callable[[tasks.Task, RunControl], ToolContext]


def open_turns(services: TurnServices, inputs: TurnInputs) -> AsyncGenerator[RunEvent]:
    """Build `RunContext` with resolved overrides, effort, summary, and transport."""
    task = inputs.task
    task_authority.assert_replay_answers(services.connection, task.id, services.tool_answers)
    prompt, tools, catalog, prefix_refreshed = inputs.pinned
    tools, run = frozen_prompt.on_the_line(
        tools, catalog, services.tool_context(task, inputs.control)
    )
    message_id, sent = inputs.pictures
    sent_pictures.remember(task.session_id, message_id, sent)
    model_override, effort = model_transports.resolve_turn_effort(
        task, inputs.chat_options, lambda: services.routing.effort_for(task, model=inputs.model)
    )
    summary = model_transports.reasoning_summary_for(task, effort, services.default_summary)
    transport = model_transports.resolve_turn_transport(
        task.subagent_type,
        lambda: services.routing.route(
            task,
            model=inputs.model,
            transport_for=lambda m: services.transport_for(
                m, model_override if m == model_override else None
            ),
        )[1],
        context=TransportContext(services.profile, services.connection, services.clock),
        transcriber=services.transcriber,
    )
    return run_turns(
        RunContext(
            services.connection,
            transport,
            task.session_id,
            instructions=prompt,
            tools=tools,
            effort=effort,
            reasoning_summary=summary,
            model_override=model_override,
            clock=services.clock,
            zone=inputs.zone,
            tool_context=run,
            control=inputs.control,
            compressor=services.compressor,
            pictures=sent_pictures.of(task.session_id),
            answer_filter=inputs.answer_filter,
            tool_answers=services.tool_answers,
            cache_scope=session_fork.cache_scope(services.connection, task),
            warm_chats=services.warm_chats,
            prefix_refreshed=prefix_refreshed,
        )
    )
