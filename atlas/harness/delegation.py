"""Bounded delegation to durable child tasks."""

import asyncio
import contextlib
import json
import logging
import re
import sqlite3
import time
import uuid
from collections.abc import Callable, Sequence
from typing import Protocol, cast

from atlas import config, files_computer
from atlas.audio_models import listens_to_audio
from atlas.browsing_place import has_browser
from atlas.connector_tiles import mac_app_tile
from atlas.harness import (
    assignment,
    code_worktree_delegation,
    deck_stops,
    proactive_research,
    session_fork,
)
from atlas.harness.control import Correction, CorrectionRefused, HandedOver
from atlas.harness.prompt import Trigger
from atlas.harness.task_context import child_blocker, worked_for
from atlas.pictures import Picture
from atlas.source_refs import inherit_sources, source_values
from atlas.store import (
    devices,
    subagent_reports,
    task_counts,
    task_sources,
    tasks,
    waits,
)
from atlas.store.db import subscribe, transaction
from atlas.store.lifecycles import TASKS
from atlas.store.run_kind import kind_of
from atlas.store.sessions import Message, active_messages, add_message
from atlas.tools.registry import (
    AUDIO_TYPES,
    CODING_AGENT,
    MEDIA,
    OFFERED_TYPES,
    ONLY_IN_CHAT,
    USERS_APPS,
    VIDEO_TYPES,
    DeviceLine,
    JsonObject,
    SubagentType,
    ToolContext,
    ToolFacts,
    subagent_manifest,
    switched_on_somewhere,
    tool_error,
)
from atlas.tools.registry import subagent_tools as kind_subagent_tools
from atlas.video_models import watches_videos

logger = logging.getLogger(__name__)

_MAC_COMMANDS = "mac_commands"

READ_WITHIN_SECONDS = 10.0


class StartChild(Protocol):
    def __call__(
        self,
        session_id: str,
        text: str,
        *,
        trigger: Trigger,
        toolset: str,
        instructions: str,
        model_text: str | None = None,
        parent_id: str,
        delegation_key: str,
        allowed_tools: frozenset[str],
        subagent_type: SubagentType,
        description: str,
        readonly: bool,
        pictures: Sequence[Picture],
    ) -> object: ...


class Delegations:
    def __init__(
        self,
        database: sqlite3.Connection,
        start: StartChild,
        now: Callable[[], float],
        stop: Callable[[str], None],
        steer: Callable[[str, str], Correction | None],
    ) -> None:
        self.database, self.start, self.now, self.stop, self.steer = (
            database,
            start,
            now,
            stop,
            steer,
        )
        self.devices: DeviceLine | None = None

    async def invoke(self, name: str, args: JsonObject, context: ToolContext) -> str:
        parent = context.run_state.task
        if parent is None or not tasks.owned(self.database, parent, now=self.now()):
            return tool_error("This task no longer owns its execution.")
        children = tasks.children(self.database, parent.id)
        if name == "Task":
            if refused := self._past_a_stop(parent, str(args.get("prompt") or "")):
                return tool_error(refused)
            return await self._start(args, context, parent, children)
        child_id = args.get("subagent_id")
        ours = self._of_the_conversation(parent)
        selected = [child for child in ours if child.id == child_id] if child_id else children
        if child_id and not selected:
            return tool_error("That Subagent was not started in this conversation.")
        if name == "StopSubagent":
            return self._stopped(args, ours, selected)
        if name == "MessageSubagent":
            text = args.get("message")
            if not child_id or not isinstance(text, str) or not text.strip():
                return tool_error("Choose a Subagent and give it its new instruction.")
            [child] = selected
            if tasks.terminal(child):
                return tool_error(_FINISHED)
            if waits.on_hand_back(child.status, child.wait_reason):
                return tool_error(_not_sent(child.id))
            said = "From Atlas: " + text.strip()
            try:
                steered = self.steer(child.id, said)
                if steered is not None:
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(asyncio.shield(steered.taken), READ_WITHIN_SECONDS)
            except HandedOver:
                return tool_error(_not_sent(child.id))
            except CorrectionRefused:
                steered = None
            if steered is None and (again := tasks.find(self.database, child.id)):
                if tasks.terminal(again):
                    return tool_error(_FINISHED)
                if waits.on_hand_back(again.status, again.wait_reason):
                    return tool_error(_not_sent(child.id))
            if steered is None:
                with transaction(self.database):
                    tasks.correct(
                        self.database,
                        child.id,
                        child.instruction,
                        now=self.now(),
                        batch=parent.epoch,
                    )
                    add_message(
                        self.database,
                        child.session_id,
                        Message("user", said),
                        now=self.now(),
                        task_id=child.id,
                    )
                self.stop(child.id)
        shown = (
            [found for c in selected if (found := tasks.find(self.database, c.id))]
            if child_id
            else tasks.children(self.database, parent.id)
        )
        checked = name == "CheckSubagent"
        if checked:
            subagent_reports.mark_reported(
                self.database, [c.id for c in shown if tasks.terminal(c)]
            )
        views = [await self._view_async(parent, c, steps=checked) for c in shown]
        return json.dumps({"children": views})

    def _permitted(
        self, subagent_type: SubagentType, readonly: bool, parent: tasks.Task, context: ToolContext
    ) -> frozenset[str]:
        return subagent_tools(
            self.database,
            subagent_type,
            readonly=readonly,
            parent=parent,
            offered=context.catalog.offered,
        )

    def _of_the_conversation(self, parent: tasks.Task) -> list[tasks.Task]:
        return [
            child
            for task in tasks.list_tasks(self.database, parent.session_id)
            if task.parent_id is None or task.id == parent.id
            for child in tasks.children(self.database, task.id)
        ]

    def _stopped(self, args: JsonObject, ours: list[tasks.Task], selected: list[tasks.Task]) -> str:
        if args.get("all") is True:
            selected = ours
        elif not args.get("subagent_id"):
            return tool_error("Name the Subagent to stop, or pass all: true.")
        outcome: dict[str, list[str]] = {"stopped": [], "already_finished": [], "not_stopped": []}
        named = [
            child.id for child in selected if waits.on_hand_back(child.status, child.wait_reason)
        ]
        if named and args.get("all") is not True:
            return tool_error(_held_by_the_user(named))
        held: list[str] = []
        for child in selected:
            if tasks.terminal(child):
                outcome["already_finished"].append(child.id)
                continue
            if child.id in named:
                held.append(child.id)
                outcome["not_stopped"].append(child.id)
                continue
            stopped = tasks.stop(self.database, child.id, now=self.now(), keeping_hand_overs=True)
            self.stop(child.id)
            below = [
                each.id
                for each in tasks.with_subagents(self.database, child.id)
                if each.id != child.id and waits.on_hand_back(each.status, each.wait_reason)
            ]
            held += below
            outcome["stopped" if child.id in stopped else "not_stopped"].append(child.id)
            outcome["not_stopped"] += below
        if outcome["stopped"]:
            subagent_reports.mark_reported(self.database, outcome["stopped"])
        return json.dumps({**outcome, "message": _held_by_the_user(held)} if held else outcome)

    def _depth_exceeded(self, parent: tasks.Task, limit: int) -> bool:
        depth, ancestor = 1, parent
        while ancestor.parent_id:
            found = tasks.find(self.database, ancestor.parent_id)
            assert found is not None
            ancestor, depth = found, depth + 1
        return depth > limit

    async def _start(
        self,
        args: JsonObject,
        context: ToolContext,
        parent: tasks.Task,
        children: list[tasks.Task],
    ) -> str:
        policy = config.execution_policy()
        if self._depth_exceeded(parent, policy.delegation_depth):
            return tool_error("This task has reached the configured delegation depth.")
        started = _started(args, context.catalog.offered)
        if isinstance(started, str):
            return tool_error(started)
        subagent_type, description, prompt = started
        key = parent.id + ":" + context.run_state.tool_call_id
        previous = tasks.delegated(self.database, key)
        launch_check = proactive_research.LaunchCheck(
            parent,
            subagent_type,
            args,
            children,
            readonly=False,
            existing_id=previous.id if previous else None,
        )
        readonly, proactive_err = proactive_research.validate_launch(launch_check)
        if proactive_err is not None:
            return tool_error(proactive_err)
        if subagent_type == "computerUse" and not has_browser():
            return tool_error(_NO_BROWSER)
        if subagent_type in ONLY_IN_CHAT and (refused := self._not_here(parent, context)):
            return tool_error(refused)
        resumed = self._resumed(args.get("resume"), subagent_type, parent)
        if isinstance(resumed, str):
            return tool_error(resumed)
        if resumed is not None:
            readonly = bool(resumed.readonly)
        media = _media(args.get(MEDIA), subagent_type, resumed=resumed is not None)
        if isinstance(media, str):
            return tool_error(media)
        if subagent_type == "computerUse" and (driving := self._driving(parent, resumed)):
            return tool_error(
                f"computerUse Subagent {driving.id} is already working in this task's browser; "
                "only one runs at a time. Steer it with MessageSubagent, or start this once it "
                "finishes."
            )
        permitted = self._permitted(subagent_type, readonly, parent, context)
        lacks = _lacks(prompt, subagent_type, readonly, context.catalog.offered - permitted)
        if previous:
            return json.dumps(await self._view_async(parent, previous))
        if resumed is None and _child_sessions(children) >= policy.children_per_task:
            return tool_error("This task has reached its child limit; use existing child results.")
        queued = task_counts.ready(self.database)
        if queued >= policy.queued_tasks:
            return tool_error("The profile task queue is full; wait for existing work to finish.")
        session_id = resumed.session_id if resumed else uuid.uuid4().hex
        raw_isolated = args.get("isolated_worktree", False)
        if raw_isolated is not None and not isinstance(raw_isolated, bool):
            return tool_error("isolated_worktree must be true or false.")
        setup = await self._prepare_child_session(
            code_worktree_delegation.CodeChildRequest(
                parent,
                session_id,
                subagent_type,
                description,
                readonly,
                bool(raw_isolated),
                resumed,
                permitted,
                assignment.instructions(self.database, parent, prompt),
                self.now(),
            ),
            prompt=prompt,
            call_id=context.run_state.tool_call_id,
        )
        if isinstance(setup, str):
            return tool_error(setup)
        instructions, model_text = setup
        self.start(
            session_id,
            prompt,
            trigger="job",
            toolset="child",
            instructions=instructions,
            model_text=model_text,
            parent_id=parent.id,
            delegation_key=key,
            allowed_tools=permitted,
            subagent_type=subagent_type,
            description=description,
            readonly=readonly,
            pictures=media,
        )
        child = tasks.current(self.database, session_id)
        assert child is not None
        subagent_reports.queue_subagent(self.database, child.id, batch=parent.epoch)
        logger.info("Subagent %s %s for parent %s started", subagent_type, child.id, parent.id)
        if args.get("run_in_background", True) is not False:
            return json.dumps({**self._view(parent, child), **lacks})
        wait = proactive_research.wait_seconds_for(subagent_type, policy.subagent_wait_seconds)
        return await self._await_child(parent, child, lacks, wait)

    async def _prepare_child_session(
        self,
        request: code_worktree_delegation.CodeChildRequest,
        *,
        prompt: str,
        call_id: str,
    ) -> tuple[str, str | None] | str:
        prepared = await code_worktree_delegation.prepare_code_child(
            self.database, request, devices=self.devices
        )
        if prepared.error is not None:
            return prepared.error
        instructions = request.instructions
        if prepared.instruction_note:
            instructions = f"{instructions}\n\n{prepared.instruction_note}".strip()
        model_text = (
            session_fork.prepare_clone(
                self.database,
                session_fork.CloneOptions(
                    parent=request.parent,
                    child_session_id=request.child_session_id,
                    prompt=prompt,
                    readonly=request.readonly,
                    resumed=request.resumed is not None,
                    now=request.now,
                    exclude_call_id=call_id,
                ),
            )
            if request.subagent_type == "clone"
            else None
        )
        if model_text is not None and prepared.instruction_note:
            model_text = f"{model_text}\n\n{prepared.instruction_note}"
        code_worktree_delegation.bind_child_session(self.database, prepared.pending_binding)
        return instructions, model_text

    async def _await_child(
        self,
        parent: tasks.Task,
        child: tasks.Task,
        lacks: dict[str, str],
        wait_seconds: float,
    ) -> str:
        child = await self._waited(child, wait_seconds)
        if child.status == "waiting" and child.wait_reason != "children":
            return json.dumps(
                {
                    **self._view(parent, child),
                    **lacks,
                    "note": f"It waits on {child.wait_reason or 'something'} before it can go "
                    "on; its result arrives as a message when it finishes.",
                }
            )
        if not tasks.terminal(child):
            return json.dumps(
                {
                    **self._view(parent, child),
                    **lacks,
                    "note": "Still running past the wait; its result arrives as a message when it "
                    "finishes.",
                }
            )
        subagent_reports.mark_reported(self.database, [child.id])
        view = await self._view_async(parent, child)
        if child.status in TASKS.group("not_done"):
            said = "was stopped" if child.status == "stopped" else "failed"
            return tool_error(f"The Subagent {said} before it finished.", **view, **lacks)
        return json.dumps({**view, **lacks})

    def _past_a_stop(self, parent: tasks.Task, prompt: str) -> str | None:
        if parent.parent_id or not kind_of(parent.toolset, parent.subagent_type).users_chat:
            return None
        return deck_stops.unapproved_build(
            prompt, active_messages(self.database, parent.session_id)
        )

    def _not_here(self, parent: tasks.Task, context: ToolContext) -> str | None:
        root = tasks.root(self.database, parent)
        if not kind_of(root.toolset, root.subagent_type).users_chat:
            return (
                "userComputerUse runs only in a chat with the user, who is there to confirm "
                "what it does on the user's computer."
            )
        if files_computer.apps_computer() is None:
            return (
                "Apps isn't available here: it works only through the Atlas app on a Mac, a"
                " Windows PC or a Linux computer, and the user has none."
            )
        if not switched_on_somewhere(context, USERS_APPS):
            return (
                "Apps isn't switched on for any of the user's computers Atlas can reach now. "
                "They can switch it on in Atlas on their Mac, PC or Linux computer "
                f"({mac_app_tile('Apps')}), with Atlas running there."
            )
        return None

    def _driving(self, parent: tasks.Task, resumed: tasks.Task | None) -> tasks.Task | None:
        return next(
            (
                child
                for child in tasks.children(self.database, parent.id)
                if child.subagent_type == "computerUse"
                and not tasks.terminal(child)
                and (resumed is None or child.session_id != resumed.session_id)
            ),
            None,
        )

    def _resumed(
        self, resume: object, subagent_type: SubagentType, parent: tasks.Task
    ) -> tasks.Task | str | None:
        if resume is None:
            return None
        named = tasks.find(self.database, resume) if isinstance(resume, str) else None
        started_by = (
            tasks.find(self.database, named.parent_id) if named and named.parent_id else None
        )
        if named is None or started_by is None or started_by.session_id != parent.session_id:
            return "That Subagent was not started in this conversation."
        latest = tasks.current(self.database, named.session_id)
        assert latest is not None
        if not tasks.terminal(latest):
            return (
                "That Subagent is still running: steer it with MessageSubagent, or resume it "
                "once it finishes."
            )
        if (latest.subagent_type or "executor") != subagent_type:
            return f"A resumed Subagent keeps its type: it is a {latest.subagent_type}."
        return latest

    async def _waited(self, child: tasks.Task, seconds: float) -> tasks.Task:
        # real clock: a time limit on waiting for the Subagent
        deadline, queued = time.monotonic() + seconds, child.epoch
        if _waited_done(child, queued) or seconds <= 0:
            return child
        loop = asyncio.get_running_loop()
        woke = asyncio.Event()

        def wake() -> None:
            if loop.is_closed():
                return
            try:
                running = asyncio.get_running_loop()
            except RuntimeError:
                running = None
            if running is loop:
                woke.set()
            else:
                with contextlib.suppress(RuntimeError):
                    loop.call_soon_threadsafe(woke.set)

        unsubscribe = subscribe(self.database, wake)
        try:
            while True:
                woke.clear()
                found = tasks.find(self.database, child.id)
                assert found is not None
                child = found
                if _waited_done(child, queued):
                    return child
                # real clock: a time limit on waiting for the Subagent
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return child
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(woke.wait(), timeout=min(0.2, remaining))
        finally:
            unsubscribe()

    async def _view_async(
        self, parent: tasks.Task, child: tasks.Task, *, steps: bool = False
    ) -> JsonObject:
        if tasks.terminal(child):
            await code_worktree_delegation.finalize_remote_worktree(
                self.database, child, devices=self.devices
            )
        return self._view(parent, child, steps=steps)

    def _view(self, parent: tasks.Task, child: tasks.Task, *, steps: bool = False) -> JsonObject:
        references = task_sources.references(self.database, child)
        inherit_sources(references)
        recent = (
            {
                "recent_steps": [
                    {**{key: step[key] for key in ("name", "summary")}, "status": _cut(step, child)}
                    for step in tasks.steps(self.database, child.id)[-_RECENT_STEPS:]
                ]
            }
            if steps
            else {}
        )
        wt = code_worktree_delegation.worktree_view(self.database, parent, child)
        return {
            **recent,
            **wt,
            "subagent_id": child.id,
            "subagent_type": child.subagent_type or "executor",
            "readonly": bool(child.readonly),
            "description": child.description,
            "status": child.status,
            "worked_for": worked_for(self.database, child, self.now()),
            "result": (
                proactive_research.wrap_research_report(child.result)
                if proactive_research.is_proactive_researcher(child)
                else task_sources.report(
                    self.database, parent, "child result " + child.id, child.result, now=self.now()
                )
            )
            if not child.superseded
            else "Superseded by the user’s correction.",
            "superseded": child.superseded,
            "wait_reason": child.wait_reason,
            "blocker": child_blocker(self.database, child),
            "source_references": source_values(references),
        }


def _waited_done(child: tasks.Task, queued: int) -> bool:
    return (
        tasks.terminal(child)
        or (child.status == "waiting" and child.wait_reason != "children")
        or (child.status == "ready" and child.epoch > queued)
    )


def subagent_tools(
    database: sqlite3.Connection,
    subagent_type: SubagentType,
    *,
    readonly: bool,
    parent: tasks.Task,
    offered: frozenset[str],
) -> frozenset[str]:
    """The tools a Subagent of `subagent_type` gets (`registry.subagent_tools`), given what
    `parent` was `offered` and whether a command can run (`_runs_commands`)."""
    if (
        code_tools := code_worktree_delegation.code_subagent_tools(
            database, parent, subagent_type=subagent_type, readonly=readonly, offered=offered
        )
    ) is not None:
        return code_tools
    facts = ToolFacts(
        parent_offered=offered,
        runs_commands=_runs_commands(database),
        readonly=readonly,
    )
    return kind_subagent_tools(kind_of("child", subagent_type, subagent=True), facts)


def _runs_commands(database: sqlite3.Connection) -> bool:
    return config.has_cloud_computer() or bool(devices.with_connector(database, _MAC_COMMANDS))


def _audio_media(
    media: list[Picture], videos: list[Picture], audios: list[Picture], *, resumed: bool
) -> list[Picture] | str:
    if videos:
        return "Only watchVideo and videoReview take a video."
    if not listens_to_audio():
        return (
            "Atlas can't listen to audio: configure an Audio model or Speech model in "
            "Settings › Models."
        )
    if not audios and not resumed:
        return (
            "Attach the audio in file_attachments or pass audio_url (a direct audio link, "
            "podcast enclosure, or web media URL)."
        )
    return media


def _media(
    given: object, subagent_type: SubagentType, *, resumed: bool = False
) -> list[Picture] | str:
    media = [
        Picture(str(each["media_type"]), str(each["data"]))
        for each in cast(list[JsonObject], given or [])
    ]
    videos = [each for each in media if each.media_type.startswith("video/")]
    audios = [each for each in media if each.media_type.startswith("audio/")]
    if subagent_type in AUDIO_TYPES:
        return _audio_media(media, videos, audios, resumed=resumed)
    if audios:
        return "Only listenAudio takes an audio attachment."
    if subagent_type not in VIDEO_TYPES:
        return "Only watchVideo and videoReview take a video." if videos else media
    if not videos:
        return (
            "Attach the video in file_attachments: one the user sent by its message_file_id, else "
            "its path."
        )
    if not watches_videos():
        return (
            "Atlas can't watch videos: it has no video model. Say so when a video matters, and"
            " never claim you watched one."
        )
    return media


def _cut(step: JsonObject, child: tasks.Task) -> str:
    if step["status"] == "started" and child.status in TASKS.group("not_done"):
        return child.status
    return str(step["status"])


_NO_BROWSER = (
    "This profile has no cloud computer, so there is no browser for a computerUse Subagent: "
    "Atlas can't open a website or a sign-in page here."
)

_FINISHED = "That Subagent has finished: continue it with Task and resume."

_RECENT_STEPS = 5

_REVIVED = "You're revived automatically with its result when it finishes, so don't wait on it."


def _not_sent(child_id: str) -> str:
    return (
        f"Subagent {child_id} is waiting on the user to hand back the screen, so it can't take "
        "a message now, and nothing was sent to it. It carries on when they press Hand back, "
        f"Skip or I'm done on its card. {_REVIVED}"
    )


def _held_by_the_user(held: list[str]) -> str:
    return (
        f"Subagent {', '.join(held)} is waiting on the user to hand back the screen and was not "
        "stopped: only the user ends that, with Hand back, Skip or I'm done on its card. If they "
        f"asked to stop, tell them to press Skip there. {_REVIVED}"
    )


def _child_sessions(children: list[tasks.Task]) -> int:
    return len({child.session_id for child in children})


_INVALID_VERIFICATION_CRITERIA = (
    "verification_criteria must be one string, with one check per line. Resend the call with the "
    "checks joined into that string, or leave verification_criteria out."
)

_VERIFICATION_INSTRUCTIONS = (
    "Before you finish, run every check above. In your final report, give concrete evidence for "
    "each one: the actual output, counts, paths, or quoted values, never just that it was "
    "verified. If a check fails or cannot be run, say so and show what you saw."
)


def _verification_criteria(value: object) -> str | None:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        items = cast(list[object], value)
        if not all(isinstance(item, str) for item in items):
            return None
        return "\n".join(stripped for item in items if (stripped := cast(str, item).strip()))
    return None


def _with_verification_criteria(prompt: str, subagent_type: SubagentType, criteria: str) -> str:
    if subagent_type != "executor" or not criteria:
        return prompt
    return (
        f"{prompt}\n\n"
        f"<verification_criteria>\n{criteria}\n</verification_criteria>\n"
        f"{_VERIFICATION_INSTRUCTIONS}"
    )


def _started(args: JsonObject, offered: frozenset[str]) -> tuple[SubagentType, str, str] | str:
    subagent_type, description, prompt = (
        args.get("subagent_type"),
        args.get("description"),
        args.get("prompt"),
    )
    if subagent_type not in OFFERED_TYPES:
        return "Choose a subagent_type: " + ", ".join(OFFERED_TYPES) + "."
    if not isinstance(prompt, str) or not prompt.strip():
        return (
            "Give the Subagent a self-contained prompt: the goal, the context and what to report."
        )
    if not isinstance(description, str) or not description.strip():
        return "Give the Subagent a short title as its description."
    criteria = _verification_criteria(args.get("verification_criteria"))
    if criteria is None:
        return _INVALID_VERIFICATION_CRITERIA
    if handed := _hands_off_code(prompt, offered):
        return handed
    full_prompt = _with_verification_criteria(prompt.strip(), subagent_type, criteria)
    return subagent_type, description.strip(), full_prompt


_TOOL_SHAPED = re.compile(r"^[A-Z][a-z0-9]+[A-Z][A-Za-z0-9]*$")


def _hands_off_code(prompt: str, offered: frozenset[str]) -> str | None:
    if CODING_AGENT not in offered or not re.search(rf"\b{CODING_AGENT}\b", prompt):
        return None
    return (
        f"No Subagent was started: a coding job is yours to launch. Call {CODING_AGENT} launch "
        "yourself, with the whole task in its prompt; the coding agent does its own looking."
    )


def _lacks(
    prompt: str, subagent_type: SubagentType, readonly: bool, withheld: frozenset[str]
) -> dict[str, str]:
    manifest = subagent_manifest(subagent_type, readonly=readonly)
    named = sorted(
        (tool, reason)
        for tool in withheld
        if _TOOL_SHAPED.match(tool)
        and re.search(rf"(?<![A-Za-z0-9_]){re.escape(tool)}(?![A-Za-z0-9_])", prompt)
        and (reason := manifest.reason(tool))
    )
    if not named:
        return {}
    names = ", ".join(tool for tool, _ in named)
    return {
        "notice": "\n".join(
            [
                f"This assignment names {names}, which the {subagent_type} Subagent does not "
                "have, so it cannot do those steps.",
                *(f"- {tool}: {reason}" for tool, reason in named),
                "If the task needs them, do those steps yourself in this turn, before you end "
                "it. The Subagent still runs and reports back on the rest.",
            ]
        )
    }
