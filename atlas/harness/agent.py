"""Agent.run(session_id, text, trigger, toolset): the harness's public face, starting a Run."""

import sqlite3
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from openai import AsyncOpenAI

from atlas.config import LanguageModelConfig, rep_timezone
from atlas.harness import (
    app_act_reading,
    auto_review,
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
    task_authority,
    task_endings,
)
from atlas.harness.auto_review_runs import RunReviews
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
from atlas.harness.prompt import Surface, Trigger
from atlas.harness.run_messages import RunMessages
from atlas.harness.side_calls import Asking
from atlas.harness.side_workers import SideCallPool
from atlas.harness.status_lines import (
    StatusLineDirector,
    StatusLineRuntime,
    StatusListener,
    no_status_listener,
)
from atlas.harness.subagent_routing import TurnRouter
from atlas.harness.titles import TitleListener, Titler
from atlas.harness.vision import Looker
from atlas.harness.wall_clock import utc_now
from atlas.memory.context import MEMORY_CHANGED
from atlas.memory.store import MemoryStore
from atlas.one_off_tasks import OneOffTasks
from atlas.pictures import Picture
from atlas.store import (
    connect_cards,
    model_setup_cards,
    review_sources,
    run_kind,
    runs,
    task_directions,
    tasks,
)
from atlas.store.allowances import ExecutionAllowance, execution_allowance
from atlas.store.approvals import take_outcomes, tell_again_from, told_in
from atlas.store.db import transaction
from atlas.store.frozen_prompts import frozen_tool_catalog
from atlas.store.sessions import (
    JsonObject,
    deactivate_from,
    drop_notes_holding,
    model_task_context,
)
from atlas.tools.registry import (
    SEND_TO_USER,
    ActionInspector,
    ActionReviewer,
    CardDesk,
    CloudComputerAccess,
    DecisionContext,
    Delegator,
    DeviceLine,
    ProviderAccess,
    ServiceContext,
    ToolContext,
    Transcriber,
    WebSearch,
    capability_names,
    within_scope,
)
from atlas.tools.registry import RunContext as ToolRunContext

type Clock = Callable[[], datetime]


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
    """Runs the agent for one profile: every run's model calls go through `openai`. Without a client
    (no key for the model's API on the server) each run ends with status "error" saying so."""

    def __init__(
        self,
        connection: sqlite3.Connection,
        openai: AsyncOpenAI | None,
        *,
        language_model: LanguageModelConfig,
        profile: str,
        clock: Clock = utc_now,
        on_title: TitleListener = _no_listener,
        on_status: StatusListener = no_status_listener,
        providers: ProviderAccess | None = None,
        devices: DeviceLine | None = None,
        cloud_computer: CloudComputerAccess | None = None,
        web: WebSearch | None = None,
        transcriber: Transcriber | None = None,
        after_run: Callable[[str], Awaitable[None]] | None = None,
        turn_ended: Callable[[str], None] | None = None,
        card_desk: CardDesk | None = None,
        prepare_review: ActionReviewer | None = None,
        inspect_action: ActionInspector | None = None,
        routine_control: Delegator | None = None,
        tool_answers: ToolAnswers | None = None,
        reviewer_openai: AsyncOpenAI | None = None,
        one_offs: OneOffTasks | None = None,
    ) -> None:
        self.owner, self.one_offs = uuid.uuid4().hex, one_offs or OneOffTasks()
        self._own_one_offs, self._restarting = one_offs is None, False
        self._messages = RunMessages(connection, self.owner)
        self._side_pool = SideCallPool(one_offs=self.one_offs, clock=clock)
        reviewer = auto_review.reviewer(
            reviewer_openai, connection, clock=clock, side_pool=self._side_pool
        )
        self._reviews = RunReviews(connection, reviewer)
        self._controls: dict[str, RunControl] = {}
        self._delegations = Delegations(
            connection, self.run, lambda: clock().timestamp(), self.stop_descendants, self.steer
        )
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
        self._routing = TurnRouter(
            openai, language_model=language_model, profile=profile, database=connection, clock=clock
        )
        self.atlas_key = self._transport.atlas_key
        self._openai, self._profile = openai, profile
        self._first_pictures: dict[str, tuple[int, Sequence[Picture]]] = {}
        self._transports = {model: self._transport}
        side = self._side_pool.transport(openai, model=model, profile=profile, database=connection)
        self._titler = Titler(
            connection,
            side,
            effort=language_model.effort.title,
            clock=clock,
            on_title=on_title,
            one_offs=self.one_offs,
        )
        status_runtime = StatusLineRuntime(
            language_model.effort.status_line, clock, self.one_offs, on_status
        )
        self.status_lines = StatusLineDirector(connection, side, status_runtime)
        self._looker = Looker(
            connection, self._transport, effort=language_model.effort.vision, clock=clock
        )
        self._compressor = Compressor(
            connection,
            self._transport,
            threshold_tokens=language_model.compress_at_tokens,
            effort=language_model.effort.compression_summary,
            clock=clock,
            rebuild_prompt=self._rebuilt_prompt,
        )

    async def _inspect(self, name: str, args: JsonObject, context: ToolContext) -> JsonObject:
        if name == "custom_mcp":
            return await mcp_effects.inspect(self._asking(), args)
        if self._inspect_action:
            return await self._inspect_action(name, args, context)
        raise ValueError("This action cannot be inspected here.")

    async def inspect_mcp_effect(self, args: JsonObject) -> JsonObject:
        """What a custom or hosted MCP call would do (`mcp_effects`: read, change, send or spend),
        as the model's own calls are checked: for a call an MCP App card makes."""
        return await mcp_effects.inspect(self._asking(), args)

    async def read_routine(
        self, sentence: str, skill: str = "", *, editing: JsonObject | None = None
    ) -> JsonObject:
        """The sentence read as a draft routine, written by `skill` (the writing-routines skill's
        text, which the caller loads) when given; with `editing`, as the change to that saved
        routine (its name, instruction and description)."""
        return await routine_reading.read(self._asking(), sentence, skill, editing=editing)

    async def request_guard(
        self, task: tasks.Task, name: str, arguments: JsonObject
    ) -> Callable[[], None] | str:
        """Check an exact preparatory read under current task authority; return its dispatch
        guard or the refusal without reaching the requested source."""
        checked = await within_scope(name, arguments, self._tool_context(task, RunControl()))
        if isinstance(checked, str):
            return checked
        assert checked.decision.authority_guard is not None
        return checked.decision.authority_guard

    async def read_app_act(
        self, words: str, shown: app_act_reading.Shown = app_act_reading.A_LIT_CARD
    ) -> app_act_reading.AppAct:
        return await app_act_reading.read(self._asking(), words, shown)

    async def revise_draft(
        self, draft: str, fields: Mapping[str, draft_revising.FieldValue], words: str
    ) -> draft_revising.Revision | None:
        """What the user's `words` make of a waiting card's `fields`: rewritten, or unclear or not
        possible with the reason; None when unusable."""
        today = self._clock().astimezone(rep_timezone() or UTC).strftime("%A %Y-%m-%d")
        return await draft_revising.rewrite(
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
        return len(controls)

    def rebuild_prompts(self) -> None:
        """Every stored session's frozen prompt built again from what Atlas holds now (Forget
        everything: none keeps a copy of the memory or the Rolodex's index it forgot), and every
        Task note's copy of changed memory dropped, as a kept session (a brief's) may hold one."""
        frozen_prompt.rebuild_every(self._connection)
        drop_notes_holding(self._connection, MEMORY_CHANGED)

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
        for control in self._controls.values():
            control.yield_for_restart()

    def name_waiting_chats(self) -> None:
        """Name the user's chats still waiting for a name, in the background
        (`Titler.name_waiting`). Call it on the event loop as the engine starts."""
        self._titler.name_waiting()

    def warm_side_calls(self) -> None:
        """Pre-warm the active subscription's lightweight side-call worker on engine start."""
        self._side_pool.warm_for(self._connection)

    async def aclose(self) -> None:
        """Stop the title and status-line calls left going, when its one-off tasks are its own;
        the engine's close before it (`api.own_work`)."""
        self.status_lines.close()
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
    ) -> tasks.Task:
        """Store a run Atlas starts itself (a change it noticed, `from_atlas` in `run`) and its new
        task, which task pickup runs later; nothing runs here."""
        now, zone = self._clock(), rep_timezone()
        with transaction(self._connection):
            self._frozen(session_id, trigger, toolset, None, now, zone, surface, from_atlas=True)
            settled = take_outcomes(self._connection, session_id, now=now.timestamp())
            sent = self._messages.content(model_text or text, settled, now, zone)
            task = self._messages.begin_task(
                session_id,
                text,
                sent,
                settled,
                trigger,
                toolset,
                now,
                None,
                (None, None, "", False),
                True,
                hidden=hidden,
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
        pictures: Sequence[Picture] = (),
        answer_filter: Callable[[str], str] | None = None,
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
    ) -> Run:
        """Store authenticated instructions and admit durable work; resumption preserves steps and
        narrowed children share root scope and cost tracking. `input_kind`: typed or spoken, kept so
        speech never makes a typed yes (`typed_yes`)."""
        now, zone, control = self._clock(), rep_timezone(), RunControl()
        kind = subagent_type or (resume_task.subagent_type if resume_task else None)
        model = session_fork.model_for_run(self._connection, session_id, kind, self._model_of(kind))
        with transaction(self._connection):
            if truncate_before is not None:
                deactivate_from(self._connection, session_id, truncate_before)
                tell_again_from(self._connection, session_id, truncate_before)
            prompt, tools, refreshed = self._frozen(
                *(session_id, trigger, toolset, instructions, now, zone, surface),
                parent_id=parent_id,
                subagent=(kind, readonly or bool(resume_task and resume_task.readonly)),
                model=model,
                from_atlas=from_atlas,
            )
            catalog = frozen_tool_catalog(self._connection, session_id)
            settled = []
            if resume_task is None or answer_text is not None:
                settled = take_outcomes(self._connection, session_id, now=now.timestamp())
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
                task = self._messages.begin_task(
                    session_id,
                    text,
                    sent,
                    settled,
                    trigger,
                    toolset,
                    now,
                    parent_id,
                    (delegation_key, subagent_type, description, readonly),
                    from_atlas,
                    input_kind=input_kind,
                )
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

        events = self._turns(
            task,
            control,
            (prompt, tools, catalog, refreshed),
            zone,
            (message_id, pictures),
            answer_filter,
            model,
        )
        if not run_kind.kind_of(toolset).sealed:
            events = self._follow_run(session_id, events, trigger, resume_task is None)
        offered = capability_names(tools, catalog)
        speaks = SEND_TO_USER in offered and task.parent_id is None
        quiet = speaks or trigger == "compose"
        track = quiet or task.parent_id is not None
        visible = self._task_events(
            task,
            self.status_lines.observe_stream(task, events) if track else events,
            control,
            model,
            names_files=self._tool_answers is None
            and trigger == "chat"
            and not speaks
            and "PublishFile" in offered,
        )
        browsing = tasks.browser_owner(self._connection, task).session_id
        stream = self.status_lines.settle_stream(task, visible) if track else visible
        out = self._then_after_run(task, browsing, stream)
        return Run(message_id, out, control, quiet, trigger == "compose" and answer_filter is None)

    def _turns(
        self,
        task: tasks.Task,
        control: RunControl,
        pinned: tuple[str, list[JsonObject], list[JsonObject], bool],
        zone: ZoneInfo | None,
        pictures: tuple[int, Sequence[Picture]],
        answer_filter: Callable[[str], str] | None,
        model: str,
    ) -> AsyncGenerator[RunEvent]:
        task_authority.assert_replay_answers(self._connection, task.id, self._tool_answers)
        prompt, tools, catalog, prefix_refreshed = pinned
        tools, run = frozen_prompt.on_the_line(tools, catalog, self._tool_context(task, control))
        message_id, sent = pictures
        sent_pictures.remember(task.session_id, message_id, sent)
        effort = self._routing.effort_for(task, model=model)
        transport = model_transports.resolve_turn_transport(
            task.subagent_type,
            lambda: self._routing.route(task, model=model, transport_for=self._transport_for)[1],
            context=TransportContext(self._profile, self._connection, self._clock),
            transcriber=self._transcriber,
        )
        return run_turns(
            RunContext(
                self._connection,
                transport,
                task.session_id,
                instructions=prompt,
                tools=tools,
                effort=effort,
                reasoning_summary=self._language_model.reasoning_summary,
                clock=self._clock,
                zone=zone,
                tool_context=run,
                control=control,
                compressor=self._compressor,
                pictures=sent_pictures.of(task.session_id),
                answer_filter=answer_filter,
                tool_answers=self._tool_answers,
                cache_scope=session_fork.cache_scope(self._connection, task),
                prefix_refreshed=prefix_refreshed,
            )
        )

    def _follow_run(
        self,
        session_id: str,
        events: AsyncIterator[RunEvent],
        trigger: Trigger,
        new_task: bool,
    ) -> AsyncIterator[RunEvent]:
        if new_task and trigger != "compose":
            events = self._titling_first(session_id, events)
        elif trigger != "compose":
            self._titler.chat_goes_on(session_id)
        return events

    def _tool_context(self, task: tasks.Task, control: RunControl) -> ToolContext:
        return ToolContext(
            task.session_id,
            MemoryStore(
                session_id=task.session_id,
                said=memory_said.said_in_task(self._connection, task, self._clock),
                clock=self._clock,
            ),
            self._connection,
            memory_writes="full"
            if run_kind.started_by_the_user(self._connection, task)
            else "heard",
            clock=self._clock,
            services=ServiceContext(
                providers=self._providers,
                cloud_computer=self._cloud_computer,
                web=self._web,
                transcriber=self._transcriber,
                look_at=self._looker.for_session(task.session_id),
                devices=self._devices,
                coding_wire=lambda messages: self._transport.coding_wire(messages=messages),
            ),
            run_state=ToolRunContext(trigger=task.trigger, stopped=control.stopped, task=task),
            decision=DecisionContext(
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
        self,
        task: tasks.Task,
        resumed: tasks.Task | None,
        message_id: int,
        pictures: Sequence[Picture],
    ) -> tuple[int, Sequence[Picture]]:
        if resumed is not None and resumed.id in self._first_pictures:
            message_id, pictures = self._first_pictures.pop(resumed.id)
        if pictures:
            self._first_pictures[task.id] = (message_id, pictures)
        return message_id, pictures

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
        try:
            running = run_record.begun(
                self._connection,
                task,
                model=model,
                now=self._clock().timestamp(),
            )
            runs.current.set(running)
            async for event in events:
                accepted_event = tasks.same_execution(self._connection, task)
                if not accepted_event:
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
                        connect_card=self._asked_card(task.session_id, event.call_id),
                    )
                if isinstance(event, MessageComplete) and event.status == "yielded":
                    now = self._clock().timestamp()
                    last = task_endings.yielded(self._connection, task, event, waiting, now=now)
                    yield last
                    continue
                if isinstance(event, MessageComplete):
                    if (
                        names_files
                        and event.status == "complete"
                        and tasks.same_execution(self._connection, task)
                    ):
                        named = "\n".join(part for part in (event.held, event.text) if part)
                        await publish_named(self._tool_context(task, control), named)
                    task_endings.finished(
                        self._connection, task, event, waiting, now=self._clock().timestamp()
                    )
                    if self._turn_ended is not None:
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
            if self._controls.get(task.id) is control:
                self._controls.pop(task.id, None)
            try:
                run_record.ended(
                    self._connection,
                    running,
                    task.id,
                    last,
                    superseded=superseded,
                    failure=failure,
                    now=self._clock().timestamp(),
                )
            finally:
                runs.current.reset(run_token)
                execution_allowance.reset(allowance_token)
                model_task_context.reset(history_token)

    def _asked_card(self, session_id: str, call_id: str) -> bool:
        return (
            connect_cards.of_call(self._connection, session_id, call_id) is not None
            or model_setup_cards.of_call(self._connection, session_id, call_id) is not None
        )

    async def _titling_first(
        self, session_id: str, events: AsyncIterator[RunEvent]
    ) -> AsyncIterator[RunEvent]:
        self._titler.rep_message_saved(session_id)
        async for event in events:
            yield event

    async def _then_after_run(
        self, task: tasks.Task, browsing: str, events: AsyncIterator[RunEvent]
    ) -> AsyncIterator[RunEvent]:
        try:
            async for event in events:
                yield event
        finally:
            if self._after_run is not None and not self._parent_still_running(task):
                await self._after_run(browsing)

    def _parent_still_running(self, task: tasks.Task) -> bool:
        current = task
        while current.subagent_type == "computerUse" and current.parent_id:
            parent = tasks.find(self._connection, current.parent_id)
            if parent is None or parent.status == "running":
                return parent is not None
            current = parent
        return False

    def _frozen(
        self,
        session_id: str,
        trigger: Trigger,
        toolset: str,
        instructions: str | None,
        now: datetime,
        zone: ZoneInfo | None,
        surface: Surface | None = None,
        *,
        parent_id: str | None = None,
        subagent: tuple[str | None, bool] = (None, False),
        model: str | None = None,
        from_atlas: bool = False,
    ) -> tuple[str, list[JsonObject], bool]:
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
        )
        return (
            prompt,
            tools,
            subagent[0] != "clone" and idle and before is not None and prompt != before,
        )

    def _rebuilt_prompt(
        self,
        session_id: str,
        *,
        parent_id: str | None = None,
        subagent: tuple[str | None, bool] = (None, False),
        model: str | None = None,
    ) -> str:
        return frozen_prompt.rebuilt(
            self._connection,
            session_id,
            model=model or self._language_model.model,
            parent_id=parent_id,
            subagent=subagent,
        )

    def _model_of(self, subagent_type: str | None) -> str:
        return model_transports.model_of(self._language_model.model, subagent_type)

    def _transport_for(self, model: str) -> OpenAITransport:
        if model not in self._transports:
            self._transports[model] = model_transports.build_transport(
                model,
                openai=self._openai,
                profile=self._profile,
                database=self._connection,
                clock=self._clock,
            )
        return self._transports[model]
