"""Agent.run(session_id, text, trigger, toolset): the harness's public face, starting a Run."""

import sqlite3
import uuid
from collections import abc
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from openai import AsyncOpenAI

from atlas.config import LanguageModelConfig, rep_timezone
from atlas.harness import (
    agent_streams,
    app_act_reading,
    auto_review,
    code_remote_prompt,
    code_run,
    draft_revising,
    frozen_prompt,
    mcp_effects,
    memory_said,
    model_transports,
    request_scope,
    routine_reading,
    run_admission,
    run_record,
    sent_pictures,
    session_fork,
    status_lines,
    task_authority,
    task_endings,
    warm_chat_sessions,
    web_extract,
)
from atlas.harness.agent_streams import execution_watch as _execution_watch
from atlas.harness.auto_review_runs import RunReviews
from atlas.harness.code_external_harness import ExternalTurnDeps, maybe_stream_turn
from atlas.harness.compression import Compressor
from atlas.harness.control import Correction, CorrectionRefused, HandedOver, RunControl
from atlas.harness.delegation import Delegations
from atlas.harness.events import (
    CorrectionTaken,
    MessageComplete,
    RunEvent,
    ToolComplete,
    ToolStart,
)
from atlas.harness.loop import RunContext, ToolAnswers, run_turns
from atlas.harness.named_files import publish_named
from atlas.harness.openai_transport import OpenAITransport
from atlas.harness.own_model import TransportContext
from atlas.harness.plan_pictures import PlanPictures
from atlas.harness.prompt import Surface, Trigger
from atlas.harness.run_messages import RunMessages
from atlas.harness.side_calls import Asking
from atlas.harness.side_workers import SideCallPool
from atlas.harness.subagent_routing import TurnRouter
from atlas.harness.subscription_web_search import SubscriptionSearcher
from atlas.harness.titles import TitleListener, Titler
from atlas.harness.vision import Looker
from atlas.harness.wall_clock import utc_now
from atlas.memory.context import MEMORY_CHANGED, RECALLED_MEMORY
from atlas.memory.store import MemoryStore
from atlas.one_off_tasks import OneOffTasks
from atlas.pictures import Picture
from atlas.store import (
    code_sessions,
    review_sources,
    run_kind,
    runs,
    sessions,
    task_directions,
    tasks,
)
from atlas.store.allowances import ExecutionAllowance, execution_allowance
from atlas.store.approvals import take_outcomes, tell_again_from, told_in
from atlas.store.db import transaction
from atlas.store.frozen_prompts import frozen_tool_catalog
from atlas.store.sessions import ChatOptions, JsonObject, model_task_context
from atlas.tools import registry as tools_reg

type Clock = abc.Callable[[], datetime]


@dataclass(frozen=True)
class Run:
    """A run that has started: the user's message is stored, `events` streams the rest, and
    `control` stops it or hands it the user's corrections."""

    message_id: int
    events: AsyncIterator[RunEvent]
    control: RunControl
    # Clients see no steps or streamed words
    # (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
    quiet: bool = False
    # A quiet Compose run with no draft filter streams its reply text live.
    streams_reply: bool = False


def _no_listener(_session_id: str, _title: str) -> None:
    pass


class Agent:
    """Runs the agent for one profile; without a client, every run ends with status "error"."""

    deliver_voice_channel: abc.Callable[[str, str, str], str | None] | None = None

    def __init__(
        self,
        connection: sqlite3.Connection,
        openai: AsyncOpenAI | None,
        *,
        language_model: LanguageModelConfig,
        profile: str,
        clock: Clock = utc_now,
        on_title: TitleListener = _no_listener,
        on_status: status_lines.StatusListener = status_lines.no_status_listener,
        providers: tools_reg.ProviderAccess | None = None,
        devices: tools_reg.DeviceLine | None = None,
        cloud_computer: tools_reg.CloudComputerAccess | None = None,
        web: tools_reg.WebSearch | None = None,
        transcriber: tools_reg.Transcriber | None = None,
        after_run: abc.Callable[[str], abc.Awaitable[None]] | None = None,
        turn_ended: abc.Callable[[str], None] | None = None,
        card_desk: tools_reg.CardDesk | None = None,
        prepare_review: tools_reg.ActionReviewer | None = None,
        inspect_action: tools_reg.ActionInspector | None = None,
        routine_control: tools_reg.Delegator | None = None,
        tool_answers: ToolAnswers | None = None,
        reviewer_openai: AsyncOpenAI | None = None,
        one_offs: OneOffTasks | None = None,
    ) -> None:
        self.owner, self.one_offs = uuid.uuid4().hex, one_offs or OneOffTasks()
        self._own_one_offs, self._restarting = one_offs is None, False
        self._messages = RunMessages(connection, self.owner)
        self._side_pool = SideCallPool(one_offs=self.one_offs, clock=clock)
        self.warm_chats = warm_chat_sessions.WarmChatPool(one_offs=self.one_offs, clock=clock)
        reviewer = auto_review.reviewer(
            reviewer_openai, connection, clock=clock, side_pool=self._side_pool
        )
        self._reviews = RunReviews(connection, reviewer)
        self._controls: dict[str, RunControl] = {}
        self._delegations = Delegations(
            connection, self.run, lambda: clock().timestamp(), self.stop_descendants, self.steer
        )
        self._delegations.devices = devices
        self._connection, self._providers, self._devices = connection, providers, devices
        self._cloud_computer, self._web, self._transcriber = cloud_computer, web, transcriber
        self._after_run, self._turn_ended = after_run, turn_ended
        self._routine_control, self._inspect_action = routine_control, inspect_action
        self._card_desk, self._prepare_review = card_desk, prepare_review
        self._language_model, self._clock, self._tool_answers = language_model, clock, tool_answers
        model = language_model.model
        self._transport = self._side_pool.transport(
            openai, model=model, profile=profile, database=connection, side_slot=False
        )
        fallback = reviewer.transport if reviewer_openai is not None else self._transport
        self._advisor = code_run.build_advisor(
            connection, self._transport_for, fallback, clock, devices=devices
        )
        self._routing = TurnRouter(
            openai, language_model=language_model, profile=profile, database=connection, clock=clock
        )
        self.atlas_key = self._transport.atlas_key
        self._openai, self._profile = openai, profile
        self._first_pictures: dict[str, tuple[int, abc.Sequence[Picture]]] = {}
        self._hydrated_remote_code: set[str] = set()
        self._transports: dict[tuple[str, str | None], OpenAITransport] = {
            (model, None): self._transport
        }
        side = self._side_pool.transport(openai, model=model, profile=profile, database=connection)
        eff = language_model.effort
        self._titler = Titler(
            connection,
            side,
            effort=eff.title,
            clock=clock,
            on_title=on_title,
            one_offs=self.one_offs,
            transport_for=self._transport_for,
        )
        status_rt = status_lines.StatusLineRuntime(
            eff.status_line,
            clock,
            self.one_offs,
            on_status,
            session_transport=lambda sid: self._side_transport_for(sid, side),
        )
        self.status_lines = status_lines.StatusLineDirector(connection, side, status_rt)
        self._looker = Looker(connection, self._transport, effort=eff.vision, clock=clock)
        self._web_extractor = web_extract.WebExtractor(
            connection, side, effort=eff.status_line, clock=clock
        )
        self._subscription_web = SubscriptionSearcher(connection, clock)
        self._plan_pictures = PlanPictures(connection)
        self._compressor = Compressor(
            connection,
            self._transport,
            threshold_tokens=language_model.compress_at_tokens,
            effort=eff.compression_summary,
            clock=clock,
            rebuild_prompt=self._rebuilt_prompt,
            devices=devices,
        )

    async def _inspect(
        self, name: str, args: JsonObject, context: tools_reg.ToolContext
    ) -> JsonObject:
        if name == "custom_mcp":
            return await mcp_effects.inspect(self._asking(), args)
        if self._inspect_action:
            return await self._inspect_action(name, args, context)
        raise ValueError("This action cannot be inspected here.")

    def inspect_mcp_effect(self, args: JsonObject) -> abc.Awaitable[JsonObject]:
        return mcp_effects.inspect(self._asking(), args)

    def read_routine(
        self, sentence: str, skill: str = "", *, editing: JsonObject | None = None
    ) -> abc.Awaitable[JsonObject]:
        return routine_reading.read(self._asking(), sentence, skill, editing=editing)

    async def request_guard(
        self, task: tasks.Task, name: str, arguments: JsonObject
    ) -> abc.Callable[[], None] | str:
        checked = await tools_reg.within_scope(
            name, arguments, self._tool_context(task, RunControl())
        )
        if isinstance(checked, str):
            return checked
        assert checked.decision.authority_guard is not None
        return checked.decision.authority_guard

    def read_app_act(
        self, words: str, shown: app_act_reading.Shown = app_act_reading.A_LIT_CARD
    ) -> abc.Awaitable[app_act_reading.AppAct]:
        return app_act_reading.read(self._asking(), words, shown)

    def revise_draft(
        self, draft: str, fields: abc.Mapping[str, draft_revising.FieldValue], words: str
    ) -> abc.Awaitable[draft_revising.Revision | None]:
        today = self._clock().astimezone(rep_timezone() or UTC).strftime("%A %Y-%m-%d")
        return draft_revising.rewrite(
            self._asking(), draft=draft, fields=fields, words=words, today=today
        )

    def _asking(self) -> Asking:
        effort = self._language_model.effort.reading
        return Asking(self._transport, effort, self._connection, self._clock().timestamp())

    def stop_descendants(self, task_id: str) -> None:
        pending = [task_id]
        while pending:
            current = pending.pop()
            if control := self._controls.get(current):
                control.stop()
            found = tasks.find(self._connection, current)
            if found is None or found.stop_requested or tasks.terminal(found):
                self._first_pictures.pop(current, None)
                if found is not None:
                    self.warm_chats.evict(found.session_id)
            if (
                found
                and found.parent_id is None
                and (found.stop_requested or tasks.terminal(found))
            ):
                self.status_lines.clear(found.session_id)
            pending.extend(child.id for child in tasks.children(self._connection, current))

    def stop_all(self) -> int:
        """Stop every run currently executing in this engine immediately."""
        controls = list(self._controls.values())
        for control in controls:
            control.stop()
        self._first_pictures.clear()
        self.warm_chats.evict_all()
        return len(controls)

    def rebuild_prompts(self) -> None:
        """Rebuild frozen prompts and drop cached memory and recall notes on Forget everything."""
        frozen_prompt.rebuild_every(self._connection)
        sessions.drop_notes_holding(self._connection, MEMORY_CHANGED)
        sessions.drop_notes_holding(self._connection, RECALLED_MEMORY)
        self._hydrated_remote_code.clear()
        self.warm_chats.evict_all()

    def steer(self, task_id: str, text: str) -> Correction | None:
        """Hand the run of `task_id` going in this engine `text` before its next model call, as the
        user cutting in reaches a chat; None when it isn't running here or no longer takes messages.
        Raises HandedOver once it ended waiting on the user's Hand back."""
        control = self._controls.get(task_id)
        if control is None:
            return None
        try:
            return control.correct(text)
        except HandedOver:
            raise
        except CorrectionRefused:
            return None

    @property
    def running_task_ids(self) -> frozenset[str]:
        return frozenset(self._controls)

    def yield_for_restart(self) -> None:
        """The engine is stopping: every run going, and any that starts after this, finishes the
        step it is on and gives its task back ready (`RunControl.yield_for_restart`)."""
        self._restarting = True
        self.warm_chats.evict_all()
        for control in self._controls.values():
            control.yield_for_restart()

    def name_waiting_chats(self) -> None:
        """Name the user's chats still waiting for a name (`Titler.name_waiting`)."""
        self._titler.name_waiting()

    def warm_side_calls(self) -> None:
        """Pre-warm the active subscription's side-call and standby workers on engine start."""
        self._side_pool.warm_for(self._connection)
        self.warm_chats.warm_codex_standby(self._connection)

    async def aclose(self) -> None:
        """Stop background workers, warm sessions, and owned one-off tasks on engine close."""
        self.status_lines.close()
        await self.warm_chats.aclose()
        await self._side_pool.aclose()
        if self._own_one_offs:
            await self.one_offs.aclose()

    def admit(
        self,
        session_id: str,
        text: str,
        *,
        trigger: Trigger,
        toolset: str,
        model_text: str | None = None,
        surface: Surface | None = None,
        hidden: bool = False,
        handoff_json: str | None = None,
    ) -> tasks.Task:
        """Store a run Atlas starts itself (a change it noticed, `from_atlas` in `run`) and its new
        task, which task pickup runs later; nothing runs here."""
        now, zone = self._clock(), rep_timezone()
        opts = model_transports.resolve_chat_options(
            self._connection, session_id, is_top_level=True, chat_options=None
        )
        model = (opts and opts.model_override) or self._language_model.model
        with transaction(self._connection):
            self._frozen(
                (session_id, trigger, toolset, None, now, zone, surface),
                model=model,
                from_atlas=True,
                chat_options=opts,
            )
            settled = take_outcomes(self._connection, session_id, now=now.timestamp())
            sent = self._messages.content(model_text or text, settled, now, zone)
            lead = (session_id, text, sent, settled, trigger, toolset, now, None)
            task = self._messages.begin_task(
                *lead, (None, None, "", False), True, hidden=hidden, handoff_json=handoff_json
            )
        review_sources.snapshot(self._connection, task.id)
        self._messages.retain_source(task, task.message_id, text, model_text, settled, now, zone)
        return task

    def run(
        self,
        session_id: str,
        text: str,
        *,
        trigger: Trigger,
        toolset: str,
        truncate_before: int | None = None,
        instructions: str | None = None,
        model_text: str | None = None,
        pictures: abc.Sequence[Picture] = (),
        answer_filter: abc.Callable[[str], str] | None = None,
        resume_task: tasks.Task | None = None,
        parent_id: str | None = None,
        delegation_key: str | None = None,
        allowed_tools: frozenset[str] | None = None,
        subagent_type: str | None = None,
        description: str = "",
        readonly: bool = False,
        answer_text: str | None = None,
        answer_authority: str | None = None,
        from_atlas: bool = False,
        surface: Surface | None = None,
        input_kind: task_directions.InputKind = "typed",
        chat_options: ChatOptions | None = None,
        bind_press: abc.Callable[[str], None] | None = None,
    ) -> Run:
        """Store authenticated instructions and admit durable work; resumption preserves steps and
        narrowed children share root scope and cost tracking. `input_kind`: typed or spoken, kept so
        speech never makes a typed yes (`typed_yes`)."""
        now, zone, control = self._clock(), rep_timezone(), RunControl()
        kind = subagent_type or (resume_task.subagent_type if resume_task else None)
        resolved, model = self._resolve_model(session_id, kind, parent_id, chat_options)
        with transaction(self._connection):
            if truncate_before is not None:
                self._truncate(session_id, truncate_before)
            sub_spec = (kind, readonly or bool(resume_task and resume_task.readonly))
            prompt, tools, refreshed = self._frozen(
                (session_id, trigger, toolset, instructions, now, zone, surface),
                parent_id=parent_id,
                subagent=sub_spec,
                model=model,
                from_atlas=from_atlas,
                chat_options=resolved,
            )
            catalog = frozen_tool_catalog(self._connection, session_id)
            need_settled = resume_task is None or answer_text is not None
            settled = (
                take_outcomes(self._connection, session_id, now=now.timestamp())
                if need_settled
                else []
            )
            sent = self._messages.content(model_text or text, settled, now, zone)
            if allowed_tools is not None and kind != "clone":
                prompt, tools, catalog = frozen_prompt.narrowed(
                    self._connection,
                    session_id,
                    (prompt, tools, catalog),
                    allowed_tools,
                    lambda sid: self._rebuilt_prompt(
                        sid, parent_id=parent_id, subagent=(subagent_type, readonly), model=model
                    ),
                )
            if resume_task is None:
                lead = (session_id, text, sent, settled, trigger, toolset, now, parent_id)
                sub = (delegation_key, subagent_type, description, readonly)
                task = self._messages.begin_task(*lead, sub, from_atlas, input_kind=input_kind)
                message_id = self._replaced(task, now.timestamp())
            else:
                task, message_id = resume_task, resume_task.message_id
                if answer_text is not None:
                    told = sent if model_text is not None or settled else None
                    message_id = self._messages.record_answer(
                        task, answer_text, told, now, answer_authority, input_kind
                    )
                    told_in(self._connection, settled, message_id)
        review_sources.snapshot(self._connection, task.id)
        self._messages.retain_source(task, message_id, text, model_text, settled, now, zone)
        message_id, pictures = self._keep_pictures(task, resume_task, message_id, pictures)
        why = run_admission.not_started(
            self._connection, task, now=now.timestamp(), resumed=resume_task is not None
        )
        if why is not None:
            return self._not_started(task, why, message_id, control)
        if parent_id is None:
            self._first_pictures.pop(task.id, None)
        if bind_press is not None:
            bind_press(task.id)
        pinned = (prompt, tools, catalog, refreshed)
        stream: AsyncIterator[RunEvent] = self._turns(
            task, control, pinned, zone, (message_id, pictures), answer_filter, model, resolved
        )
        if not run_kind.kind_of(toolset).sealed:
            stream = agent_streams.titled(
                self._titler, session_id, stream, trigger, new_task=resume_task is None
            )
        offered = tools_reg.capability_names(tools, catalog)
        return self._wrap_run(
            task, stream, control, (offered, model, message_id, answer_filter is None)
        )

    def _resolve_model(
        self, sid: str, kind: str | None, parent_id: str | None, opts: ChatOptions | None
    ) -> tuple[ChatOptions | None, str]:
        resolved = model_transports.resolve_chat_options(
            self._connection,
            sid,
            is_top_level=parent_id is None and kind is None,
            chat_options=opts,
        )
        base = (resolved and resolved.model_override) or code_run.model_override_for(
            self._connection, sid, kind, self._model_of(kind), parent_id=parent_id
        )
        return resolved, session_fork.model_for_run(self._connection, sid, kind, base)

    def _wrap_run(
        self,
        task: tasks.Task,
        stream_in: AsyncIterator[RunEvent],
        control: RunControl,
        meta: tuple[frozenset[str], str, int, bool],
    ) -> Run:
        offered, model, message_id, raw_compose = meta
        speaks = tools_reg.SEND_TO_USER in offered and task.parent_id is None
        quiet = speaks or task.trigger == "compose"
        track = quiet or task.parent_id is not None
        chat = task.trigger == "chat" and not speaks
        names_files = self._tool_answers is None and chat and "PublishFile" in offered
        observed = self.status_lines.observe_stream(task, stream_in) if track else stream_in
        visible = self._task_events(task, observed, control, model, names_files=names_files)
        stream = self.status_lines.settle_stream(task, visible) if track else visible
        out = agent_streams.then_after_run(self._connection, task, stream, self._after_run)
        return Run(message_id, out, control, quiet, task.trigger == "compose" and raw_compose)

    def _turns(
        self,
        task: tasks.Task,
        control: RunControl,
        pinned: tuple[str, list[JsonObject], list[JsonObject], bool],
        zone: ZoneInfo | None,
        pictures: tuple[int, abc.Sequence[Picture]],
        answer_filter: abc.Callable[[str], str] | None,
        model: str,
        chat_options: ChatOptions | None,
    ) -> abc.AsyncGenerator[RunEvent]:
        task_authority.assert_replay_answers(self._connection, task.id, self._tool_answers)
        prompt, tools, catalog, prefix_refreshed = pinned
        tools, run = frozen_prompt.on_the_line(tools, catalog, self._tool_context(task, control))
        message_id, sent = pictures
        sent_pictures.remember(task.session_id, message_id, sent)
        adv = code_run.advisor_for_task(self._advisor, task)
        deps = ExternalTurnDeps(self._devices, self._card_desk, ask_advisor=adv)
        if ext := maybe_stream_turn(self._connection, task, control, clock=self._clock, deps=deps):
            return ext
        model_override, effort = model_transports.resolve_turn_effort(
            task,
            chat_options,
            lambda: code_run.effort_override_for(
                self._connection,
                task.session_id,
                task.subagent_type,
                self._routing.effort_for(task, model=model),
            ),
        )
        transport = model_transports.resolve_turn_transport(
            task.subagent_type,
            lambda: self._routing.route(
                task,
                model=model,
                transport_for=lambda m: self._transport_for(
                    m, model_override=model_override if m == model_override else None
                ),
            )[1],
            context=TransportContext(self._profile, self._connection, self._clock),
            transcriber=self._transcriber,
        )
        default_summary = model_transports.reasoning_summary_for(
            task, effort, self._language_model.reasoning_summary
        )
        summary, max_iterations = code_run.turn_settings(self._connection, task, default_summary)
        ctx = RunContext(
            self._connection,
            transport,
            task.session_id,
            prompt,
            tools,
            effort,
            self._clock,
            zone,
            run,
            control,
            self._compressor,
            pictures=sent_pictures.of(task.session_id),
            answer_filter=answer_filter,
            tool_answers=self._tool_answers,
            cache_scope=session_fork.cache_scope(self._connection, task),
            warm_chats=self.warm_chats,
            reasoning_summary=summary,
            model_override=model_override,
            max_iterations=max_iterations,
            prefix_refreshed=prefix_refreshed,
        )
        offered = tools_reg.capability_names(tools, catalog)
        hydration = code_remote_prompt.RemoteHydration(
            self._devices, self._hydrated_remote_code, task, offered, model
        )
        return code_remote_prompt.stream_hydrated_turns(run_turns, ctx, hydration)

    def _tool_context(self, task: tasks.Task, control: RunControl) -> tools_reg.ToolContext:
        mem_writes = "full" if run_kind.started_by_the_user(self._connection, task) else "heard"
        return tools_reg.ToolContext(
            task.session_id,
            MemoryStore(
                session_id=task.session_id,
                said=memory_said.said_in_task(self._connection, task, self._clock),
                clock=self._clock,
            ),
            self._connection,
            memory_writes=mem_writes,
            clock=self._clock,
            services=tools_reg.ServiceContext(
                providers=self._providers,
                cloud_computer=self._cloud_computer,
                web=self._web,
                subscription_web=self._subscription_web,
                plan_pictures=self._plan_pictures,
                transcriber=self._transcriber,
                look_at=self._looker.for_session(task.session_id),
                extract_web=self._web_extractor.for_session(task.session_id),
                devices=self._devices,
                coding_wire=self._transport.coding_wire,
                ask_advisor=code_run.advisor_for_task(self._advisor, task),
                deliver_voice_channel=self.deliver_voice_channel,
            ),
            run_state=tools_reg.RunContext(
                trigger=task.trigger, stopped=control.stopped, task=task
            ),
            decision=tools_reg.DecisionContext(
                delegate=self._delegations.invoke,
                authorize=request_scope.check,
                card_desk=self._card_desk,
                prepare_review=self._prepare_review,
                inspect_action=self._inspect,
                routine_control=self._routine_control,
                auto_review=self._reviews,
            ),
        )

    def _not_started(
        self, task: tasks.Task, why: run_admission.NotStarted, message_id: int, control: RunControl
    ) -> Run:
        if why == "full":
            self._first_pictures.pop(task.id, None)
        return Run(message_id, run_admission.told(why), control)

    def _replaced(self, task: tasks.Task, now: float) -> int:
        if task.trigger == "chat" and task.parent_id is None:
            for each in run_admission.replaced(self._connection, task, now=now):
                if (kept := self._first_pictures.pop(each, None)) is not None:
                    sent_pictures.remember(task.session_id, *kept)
        return task.message_id

    def _keep_pictures(
        self, task: tasks.Task, resumed: tasks.Task | None, mid: int, pics: abc.Sequence[Picture]
    ) -> tuple[int, abc.Sequence[Picture]]:
        if resumed is not None and resumed.id in self._first_pictures:
            mid, pics = self._first_pictures.pop(resumed.id)
        if pics:
            self._first_pictures[task.id] = (mid, pics)
        return mid, pics

    async def _task_events(
        self,
        task: tasks.Task,
        events: AsyncIterator[RunEvent],
        control: RunControl,
        model: str,
        *,
        names_files: bool = False,
    ) -> AsyncIterator[RunEvent]:
        self._controls[task.id] = control
        if self._restarting:
            control.yield_for_restart()
        waiting = None
        history_token = model_task_context.set(task.id)
        allowance = ExecutionAllowance(self._connection, task.id, self._clock)
        allowance_token = execution_allowance.set(allowance)
        running = None
        run_token = runs.current.set(None)
        last: MessageComplete | None = None
        started: dict[str, ToolStart] = {}
        superseded, failure = False, None
        same_execution, unsub_watch = _execution_watch(self._connection, task)
        try:
            running = run_record.begun(
                self._connection, task, model=model, now=self._clock().timestamp()
            )
            runs.current.set(running)
            async for event in events:
                if not same_execution(event):
                    if isinstance(event, MessageComplete):
                        superseded = True
                        last = MessageComplete("interrupted", "", usage=event.usage)
                        yield last
                    continue
                if isinstance(event, ToolStart):
                    started[event.call_id] = event
                if isinstance(event, CorrectionTaken):
                    waiting = None
                if isinstance(event, ToolComplete) and event.ok and event.ends_run:
                    begun = started.get(event.call_id)
                    waiting = task_endings.waits_on_the_user(
                        event.name,
                        begun.arguments if begun else {},
                        waiting,
                        connect_card=agent_streams.asked_card(
                            self._connection, task.session_id, event.call_id
                        ),
                    )
                if isinstance(event, MessageComplete) and event.status == "yielded":
                    now = self._clock().timestamp()
                    last = task_endings.yielded(self._connection, task, event, waiting, now=now)
                    yield last
                    continue
                if isinstance(event, MessageComplete):
                    if names_files and event.status == "complete":
                        named = "\n".join(part for part in (event.held, event.text) if part)
                        await publish_named(self._tool_context(task, control), named)
                    now = self._clock().timestamp()
                    event = task_endings.finished(self._connection, task, event, waiting, now=now)
                    if event.status != "yielded" and self._turn_ended is not None:
                        self._turn_ended(task.session_id)
                    current = tasks.find(self._connection, task.id)
                    if (
                        event.status == "complete"
                        and current
                        and current.status == "waiting"
                        and current.wait_reason == "command"
                    ):
                        event = MessageComplete("yielded", "", usage=event.usage)
                    last = event
                yield event
        except BaseException as error:
            failure = error
            raise
        finally:
            unsub_watch()
            if self._controls.get(task.id) is control:
                self._controls.pop(task.id, None)
            try:
                now = self._clock().timestamp()
                run_record.ended(
                    self._connection,
                    running,
                    task.id,
                    last,
                    superseded=superseded,
                    failure=failure,
                    now=now,
                )
            finally:
                runs.current.reset(run_token)
                execution_allowance.reset(allowance_token)
                model_task_context.reset(history_token)

    def _frozen(
        self,
        base: tuple[str, Trigger, str, str | None, datetime, ZoneInfo | None, Surface | None],
        *,
        parent_id: str | None = None,
        subagent: tuple[str | None, bool] = (None, False),
        model: str | None = None,
        from_atlas: bool = False,
        chat_options: ChatOptions | None = None,
    ) -> tuple[str, list[JsonObject], bool]:
        session_id, trigger, toolset, instructions, now, zone, surface = base
        idle = frozen_prompt.idle_stale(self._connection, session_id, now)
        before = frozen_prompt.frozen_system_prompt(self._connection, session_id) if idle else None
        prompt, tools = frozen_prompt.frozen(
            self._connection,
            session_id,
            trigger=trigger,
            toolset=toolset,
            instructions=instructions,
            now=now,
            zone=zone,
            surface=surface,
            model=model or self._language_model.model,
            parent_id=parent_id,
            subagent=subagent,
            from_atlas=from_atlas,
            devices=self._devices,
            chat_options=chat_options,
        )
        rebuilt = subagent[0] != "clone" and idle and before is not None and prompt != before
        return prompt, tools, rebuilt

    def _rebuilt_prompt(
        self,
        sid: str,
        *,
        parent_id: str | None = None,
        subagent: tuple[str | None, bool] = (None, False),
        model: str | None = None,
    ) -> str:
        fallback = self._language_model.model
        resolved = frozen_prompt.session_model(self._connection, sid, model) or fallback
        return frozen_prompt.rebuilt(
            self._connection, sid, model=resolved, parent_id=parent_id, subagent=subagent
        )

    def _truncate(self, session_id: str, truncate_before: int) -> None:
        sessions.deactivate_from(self._connection, session_id, truncate_before)
        tell_again_from(self._connection, session_id, truncate_before)
        self.warm_chats.evict(session_id)

    def _model_of(self, subagent_type: str | None) -> str:
        return model_transports.model_of(self._language_model.model, subagent_type)

    def _side_transport_for(self, session_id: str, default: OpenAITransport) -> OpenAITransport:
        override = code_sessions.atlas_model_override(self._connection, session_id)
        return self._transport_for(override) if override else default

    def _transport_for(self, model: str, *, model_override: str | None = None) -> OpenAITransport:
        key = (model, model_override)
        if key not in self._transports:
            context = TransportContext(self._profile, self._connection, self._clock, model_override)
            self._transports[key] = model_transports.build_transport(
                model, openai=self._openai, context=context
            )
        return self._transports[key]
