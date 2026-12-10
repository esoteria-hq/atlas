"""Slot transport and effort routing for background runs and interactive subagents."""

import sqlite3
from collections.abc import Callable
from datetime import datetime

from openai import AsyncOpenAI

from atlas.config import Effort, LanguageModelConfig
from atlas.harness import session_fork, subscription_choice
from atlas.harness.openai_transport import OpenAITransport
from atlas.store import model_keys, run_kind, tasks


def _active_subagent_model(
    database: sqlite3.Connection,
    task: tasks.Task,
    *,
    model: str,
    default_model: str,
    started_by_user: bool,
) -> model_keys.SubagentModel | None:
    """The configured subagent model that applies to `task`, or None to stay on primary."""
    if (
        task.parent_id is None
        or not started_by_user
        or model != default_model
        or task.subagent_type == "clone"
    ):
        return None
    sub = model_keys.saved_subagent(database)
    if sub is None:
        return None
    if sub.mode == "subscription":
        return sub if subscription_choice.chosen(database) == sub.subscription else None
    if sub.refused_at is not None or (
        task.subagent_type == "computerUse" and sub.server is not None and not sub.server.sees
    ):
        return None
    return sub


class TurnRouter:
    """Owns the background and subagent slot transports and resolves effort + transport per turn."""

    def __init__(
        self,
        openai: AsyncOpenAI | None,
        *,
        language_model: LanguageModelConfig,
        profile: str,
        database: sqlite3.Connection,
        clock: Callable[[], datetime],
    ) -> None:
        self._database = database
        self._language_model = language_model
        self._bg_transport = OpenAITransport(
            openai,
            model=language_model.model,
            profile=profile,
            database=database,
            clock=clock,
            background=True,
        )
        self._subagent_transport = OpenAITransport(
            openai,
            model=language_model.model,
            profile=profile,
            database=database,
            clock=clock,
            subagent=True,
        )

    def effort_for(self, task: tasks.Task, *, model: str) -> Effort:
        is_background = task.trigger not in {"chat", "compose"}
        started_by_user = run_kind.started_by_the_user(self._database, task)
        active_sub = _active_subagent_model(
            self._database,
            task,
            model=model,
            default_model=self._language_model.model,
            started_by_user=started_by_user,
        )
        return (
            (model_keys.effort(self._database) or self._language_model.effort.run)
            if not is_background
            else (
                (active_sub.effort if active_sub is not None else None)
                or self._language_model.effort.background_run
            )
        )

    def route(
        self,
        task: tasks.Task,
        *,
        model: str,
        transport_for: Callable[[str], OpenAITransport],
    ) -> tuple[Effort, OpenAITransport]:
        is_background = task.trigger not in {"chat", "compose"}
        started_by_user = run_kind.started_by_the_user(self._database, task)
        active_sub = _active_subagent_model(
            self._database,
            task,
            model=model,
            default_model=self._language_model.model,
            started_by_user=started_by_user,
        )
        effort = (
            (model_keys.effort(self._database) or self._language_model.effort.run)
            if not is_background
            else (
                (active_sub.effort if active_sub is not None else None)
                or self._language_model.effort.background_run
            )
        )
        uses_bg = (
            is_background
            and not started_by_user
            and not session_fork.shares_parent_transport(self._database, task)
        )
        if uses_bg and model == self._language_model.model:
            transport = self._bg_transport
        elif active_sub is not None and active_sub.mode == "provider":
            transport = self._subagent_transport
        else:
            transport = transport_for(model)
        return effort, transport
