"""Slot transport and effort routing for background runs and subagents."""

import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import Literal, cast

from openai import AsyncOpenAI

from atlas.config import Effort, LanguageModelConfig
from atlas.harness import session_fork, subscription_choice
from atlas.harness.openai_transport import OpenAITransport
from atlas.store import model_keys, run_kind, sessions, tasks


def _active_subagent_model(
    database: sqlite3.Connection,
    task: tasks.Task,
    *,
    model: str,
    default_model: str,
) -> model_keys.SubagentModel | None:
    """The configured subagent model that applies to `task`, or None to stay on primary."""
    if task.parent_id is None or model != default_model or task.subagent_type == "clone":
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


def _active_background_model(database: sqlite3.Connection) -> model_keys.BackgroundModel | None:
    """The configured background model/effort setting that applies now, or None."""
    bg = model_keys.saved_background_setting(database)
    if bg is None:
        return None
    if bg.mode == "inherit":
        return bg
    if bg.mode == "subscription":
        return bg if subscription_choice.chosen(database) == bg.subscription else None
    return bg if bg.refused_at is None else None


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

    def _primary_slot_effort(
        self, slot: Literal["background_run", "subagent_run"], *, model: str
    ) -> Effort:
        if model != self._language_model.model:
            return model_keys.default_slot_effort(slot, model=model)
        if (on := subscription_choice.chosen(self._database)) is not None:
            sub = model_keys.subscription(self._database)
            sub_model = sub.model if sub is not None and sub.name == on else None
            return model_keys.default_slot_effort(slot, model=sub_model)
        own = model_keys.saved(self._database)
        if own is not None and own.refused_at is None:
            return model_keys.default_slot_effort(slot, model=own.model, provider_name=own.provider)
        return cast(Effort, getattr(self._language_model.effort, slot))

    def _background_effort(self, *, model: str) -> Effort:
        active_bg = _active_background_model(self._database)
        if active_bg is not None and active_bg.effort is not None:
            return active_bg.effort
        if active_bg is not None and active_bg.mode == "subscription":
            return model_keys.default_slot_effort("background_run", model=active_bg.model)
        if active_bg is not None and active_bg.mode == "provider":
            return model_keys.default_slot_effort(
                "background_run", model=active_bg.model, provider_name=active_bg.provider
            )
        return self._primary_slot_effort("background_run", model=model)

    def _subagent_effort(self, task: tasks.Task, *, model: str) -> Effort:
        active_sub = _active_subagent_model(
            self._database,
            task,
            model=model,
            default_model=self._language_model.model,
        )
        if active_sub is not None and active_sub.effort is not None:
            return active_sub.effort
        if task.subagent_type == "codeExplorer":
            return "low"
        if active_sub is None:
            return self._primary_slot_effort("subagent_run", model=model)
        provider_name = active_sub.provider if active_sub.mode == "provider" else None
        return model_keys.default_slot_effort(
            "subagent_run", model=active_sub.model, provider_name=provider_name
        )

    def _clone_effort(self, task: tasks.Task, *, model: str) -> Effort:
        assert task.parent_id is not None
        parent = tasks.find(self._database, task.parent_id)
        if parent is not None:
            if parent.parent_id is None:
                parent_session = sessions.find_session(self._database, parent.session_id)
                if parent_session is not None and parent_session.effort_override is not None:
                    return parent_session.effort_override
            return self.effort_for(parent, model=model)
        if run_kind.started_by_the_user(self._database, task):
            return model_keys.effort(self._database) or self._language_model.effort.run
        return self._background_effort(model=model)

    def effort_for(self, task: tasks.Task, *, model: str) -> Effort:
        if task.trigger == "compose":
            return self._language_model.effort.compose
        if task.parent_id is not None:
            if task.subagent_type == "clone":
                return self._clone_effort(task, model=model)
            return self._subagent_effort(task, model=model)
        if task.trigger != "chat":
            return self._background_effort(model=model)
        return model_keys.effort(self._database) or self._language_model.effort.run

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
        )
        effort = self.effort_for(task, model=model)
        if active_sub is not None:
            transport = (
                self._subagent_transport if active_sub.mode == "provider" else transport_for(model)
            )
            return effort, transport
        uses_bg = (
            is_background
            and not started_by_user
            and not session_fork.shares_parent_transport(self._database, task)
            and model_keys.has_working_background(self._database)
        )
        if uses_bg and model == self._language_model.model:
            transport = self._bg_transport
        else:
            transport = transport_for(model)
        return effort, transport
