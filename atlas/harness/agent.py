"""Agent.run(session_id, text, trigger, toolset): the harness's public face, starting a Run."""

import sqlite3
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from openai import AsyncOpenAI

from atlas import provider_keys, video_models
from atlas.config import LanguageModelConfig, rep_timezone, secret, subagent_models
from atlas.harness import (
    app_act_reading,
    auto_review,
    draft_revising,
    frozen_prompt,
    mcp_effects,
    memory_said,
    own_model,
    request_scope,
    routine_reading,
    run_admission,
    run_record,
    sent_pictures,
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
from atlas.harness.gemini_transport import GeminiTransport
from atlas.harness.loop import RunContext, ToolAnswers, run_turns
from atlas.harness.model_apis import GEMINI, api_of
from atlas.harness.named_files import publish_named
from atlas.harness.openai_transport import OpenAITransport, client_from_config
from atlas.harness.prompt import Surface, Trigger
from atlas.harness.run_messages import RunMessages
from atlas.harness.side_calls import Asking
from atlas.harness.speaking import status_lined
from atlas.harness.titles import TitleListener, Titler
from atlas.harness.video_composite import CompositeVideoTransport
from atlas.harness.vision import Looker
from atlas.harness.wall_clock import utc_now
from atlas.memory.context import MEMORY_CHANGED
from atlas.memory.store import MemoryStore
from atlas.model_providers import ServerModel
from atlas.one_off_tasks import OneOffTasks
from atlas.pictures import Picture
from atlas.store import (
    connect_cards,
    model_keys,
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
    VIDEO_TYPES,
    ActionInspector,
    ActionReviewer,
    CardDesk,
    CloudComputerAccess,
    Delegator,
    DeviceLine,
    Lookups,
    ProviderAccess,
    ToolContext,
    Transcriber,
    WebSearch,
    capability_names,
    within_scope,
)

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
        providers: ProviderAccess | None = None,
        devices: DeviceLine | None = None,
        cloud_computer: CloudComputerAccess | None = None,
        web: WebSearch | None = None,
        transcriber: Transcriber | None = None,
        blitz: Lookups | None = None,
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
        self.owner = uuid.uuid4().hex
        self.one_offs = one_offs or OneOffTasks()
        self._own_one_offs = one_offs is None
        self._messages = RunMessages(connection, self.owner)
        self._reviews = RunReviews(
            connection, auto_review.reviewer(reviewer_openai, connection, clock=clock)
        )
        self._controls: dict[str, RunControl] = {}
        self._restarting = False
        self._delegations = Delegations(
            connection,
            self.run,
            lambda: clock().timestamp(),
            self.stop_descendants,
            self.steer,
        )
        self._connection = connection
        self._providers = providers
        self._devices = devices
        self._cloud_computer = cloud_computer
        self._web = web
        self._transcriber = transcriber
        self._blitz = blitz
        self._after_run = after_run
        self._turn_ended = turn_ended
        self._routine_control = routine_control
        self._inspect_action = inspect_action
        self._card_desk = card_desk
        self._prepare_review = prepare_review
        self._language_model = language_model
        self._clock = clock
        self._tool_answers = tool_answers
        self._transport = OpenAITransport(
            openai, model=language_model.model, profile=profile, database=connection, clock=clock
        )
        self._bg_transport = OpenAITransport(
            openai,
            model=language_model.model,
            profile=profile,
            database=connection,
            clock=clock,
            background=True,
        )
        self.atlas_key = self._transport.atlas_key
        self._openai, self._profile = openai, profile
        self._first_pictures: dict[str, tuple[int, Sequence[Picture]]] = {}
        self._transports = {language_model.model: self._transport}
        self._titler = Titler(
            connection,
            self._transport,
            effort=language_model.effort.title,
            clock=clock,
            on_title=on_title,
            one_offs=self.one_offs,
        )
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
        assert checked.authority_guard is not None
        return checked.authority_guard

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
        return Asking(
            self._transport,
            self._language_model.effort.reading,
            self._connection,
            self._clock().timestamp(),
        )

    def stop_descendants(self, task_id: str) -> None:
        pending = [task_id]
        while pending:
            current = pending.pop()
            if control := self._controls.get(current):
                control.stop()
            found = tasks.find(self._connection, current)
            if found is None or found.stop_requested or tasks.terminal(found):
                self._first_pictures.pop(current, None)
            pending.extend(child.id for child in tasks.children(self._connection, current))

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

    async def aclose(self) -> None:
        """Stop the title calls left going, when its one-off tasks are its own; the engine's
        close before it (`api.own_work`)."""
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
        model = self._model_of(
            subagent_type or (resume_task.subagent_type if resume_task else None)
        )
        with transaction(self._connection):
            if truncate_before is not None:
                deactivate_from(self._connection, session_id, truncate_before)
                tell_again_from(self._connection, session_id, truncate_before)
            prompt, tools = self._frozen(
                *(session_id, trigger, toolset, instructions, now, zone, surface),
                parent_id=parent_id,
                subagent=(subagent_type, readonly),
                model=model,
                from_atlas=from_atlas,
            )
            catalog = frozen_tool_catalog(self._connection, session_id)
            settled = []
            if resume_task is None or answer_text is not None:
                settled = take_outcomes(self._connection, session_id, now=now.timestamp())
            sent = self._messages.content(model_text or text, settled, now, zone)
            if allowed_tools is not None:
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
            (prompt, tools, catalog),
            zone,
            (message_id, pictures),
            answer_filter,
            model,
        )
        if trigger == "compose":
            events = status_lined(events)
        reviewed = (
            events
            if run_kind.kind_of(toolset).sealed
            else self._follow_run(session_id, events, trigger, resume_task is None)
        )
        offered = capability_names(tools, catalog)
        speaks = SEND_TO_USER in offered
        visible = self._task_events(
            task,
            reviewed,
            control,
            model,
            names_files=self._tool_answers is None
            and trigger == "chat"
            and not speaks
            and "PublishFile" in offered,
        )
        browsing = tasks.browser_owner(self._connection, task).session_id
        quiet = speaks or trigger == "compose"
        return Run(message_id, self._then_after_run(task, browsing, visible), control, quiet)

    def _turns(
        self,
        task: tasks.Task,
        control: RunControl,
        pinned: tuple[str, list[JsonObject], list[JsonObject]],
        zone: ZoneInfo | None,
        pictures: tuple[int, Sequence[Picture]],
        answer_filter: Callable[[str], str] | None,
        model: str,
    ) -> AsyncGenerator[RunEvent]:
        task_authority.assert_replay_answers(self._connection, task.id, self._tool_answers)
        prompt, tools, catalog = pinned
        tools, run = frozen_prompt.on_the_line(tools, catalog, self._tool_context(task, control))
        message_id, sent = pictures
        sent_pictures.remember(task.session_id, message_id, sent)
        is_background = task.trigger not in {"chat", "compose"}
        effort = (
            (model_keys.effort(self._connection) or self._language_model.effort.run)
            if not is_background
            else self._language_model.effort.background_run
        )
        transport = (
            self._video_transport(model)
            if task.subagent_type in VIDEO_TYPES
            else self._bg_transport
            if is_background and model == self._language_model.model
            else self._transport_for(model)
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
            providers=self._providers,
            cloud_computer=self._cloud_computer,
            web=self._web,
            transcriber=self._transcriber,
            blitz=self._blitz,
            trigger=task.trigger,
            memory_writes="full"
            if run_kind.started_by_the_user(self._connection, task)
            else "heard",
            look_at=self._looker.for_session(task.session_id),
            clock=self._clock,
            stopped=control.stopped,
            devices=self._devices,
            coding_wire=lambda messages: self._transport.coding_wire(messages=messages),
            task=task,
            delegate=self._delegations.invoke,
            authorize=request_scope.check,
            card_desk=self._card_desk,
            prepare_review=self._prepare_review,
            inspect_action=self._inspect,
            routine_control=self._routine_control,
            auto_review=self._reviews,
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
                        connect_card=connect_cards.of_call(
                            self._connection, task.session_id, event.call_id
                        )
                        is not None,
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
            if parent is None:
                return False
            if parent.status == "running":
                return True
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
    ) -> tuple[str, list[JsonObject]]:
        return frozen_prompt.frozen(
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
        default = self._language_model.model
        if subagent_type in VIDEO_TYPES and (chosen := video_models.in_use()) is not None:
            return chosen.model
        model = subagent_models().get(subagent_type, default) if subagent_type else default
        api = api_of(model)
        if api is GEMINI or api == api_of(default) or secret(api.key_name):
            return model
        return default

    def _video_transport(self, model: str) -> Any:
        chosen = video_models.in_use()
        if chosen is None:
            return self._transport_for(model)
        if chosen.provider.id == "gemini":
            key = provider_keys.value("GEMINI_API_KEY")
            return GeminiTransport(
                key,
                model=chosen.model,
                profile=self._profile,
                database=self._connection,
                clock=self._clock,
            )
        if chosen.provider.id == "model-server":
            local = video_models.server()
            if local is None:
                return self._transport_for(model)
            key = provider_keys.value(video_models.SERVER_KEY_NAME) or ""
            inner = own_model.transport_for(
                "model-server",
                chosen.model,
                key,
                profile=self._profile,
                database=self._connection,
                clock=self._clock,
                server=ServerModel(address=local.address, window=None, acts=False, sees=True),
            )
            return CompositeVideoTransport(inner)
        key = (provider_keys.value(chosen.key) if chosen.key else None) or ""
        inner = own_model.transport_for(
            chosen.provider.id,
            chosen.model,
            key,
            profile=self._profile,
            database=self._connection,
            clock=self._clock,
        )
        return CompositeVideoTransport(inner)

    def _transport_for(self, model: str) -> OpenAITransport:
        if model not in self._transports:
            if api_of(model) is GEMINI:
                key = secret(GEMINI.key_name)
                self._transports[model] = GeminiTransport(
                    key,
                    model=model,
                    profile=self._profile,
                    database=self._connection,
                    clock=self._clock,
                )
            else:
                client = client_from_config(model) or self._openai
                self._transports[model] = OpenAITransport(
                    client,
                    model=model,
                    profile=self._profile,
                    database=self._connection,
                    clock=self._clock,
                )
        return self._transports[model]
