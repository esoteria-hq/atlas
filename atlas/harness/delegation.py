"""Bounded delegation to durable child tasks: each Subagent has a type, whose kind's tools
(`registry.subagent_tools`) narrow the parent's, and its assignment
(`assignment.instructions`); Atlas's own lookups only while the task family has a paid quote that
still covers lookups."""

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

from atlas import config
from atlas.browsing_place import has_browser
from atlas.config import watches_videos
from atlas.connector_tiles import mac_app_tile
from atlas.harness import assignment, deck_stops
from atlas.harness.control import Correction, CorrectionRefused, HandedOver
from atlas.harness.prompt import Trigger
from atlas.harness.task_context import child_blocker, worked_for
from atlas.pictures import Picture
from atlas.source_refs import inherit_sources, source_values
from atlas.store import (
    devices,
    sales_quotes,
    subagent_reports,
    task_counts,
    task_sources,
    tasks,
    waits,
)
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS
from atlas.store.run_kind import kind_of
from atlas.store.sessions import Message, active_messages, add_message
from atlas.tools.registry import (
    CODING_AGENT,
    MEDIA,
    OFFERED_TYPES,
    ONLY_IN_CHAT,
    USERS_APPS,
    VIDEO_TYPES,
    JsonObject,
    SubagentType,
    ToolContext,
    ToolFacts,
    subagent_manifest,
    switched_on_somewhere,
    tool_error,
)
from atlas.tools.registry import subagent_tools as kind_subagent_tools

logger = logging.getLogger(__name__)

# The switch that lets a command run on one of the user's computers (`devices.CONNECTOR_NAMES`).
_MAC_COMMANDS = "mac_commands"

# How long MessageSubagent waits for a running helper to read its words, to hear if it handed the
# Screen to the user first. A helper reads only between steps, and a step (a command, a browser
# action, a model call) can run for minutes: past this its words stay queued for its next step and
# the chat's turn goes on. Tests shorten it.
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
        self.database, self.start, self.now, self.stop = database, start, now, stop
        self.steer = steer

    async def invoke(self, name: str, args: JsonObject, context: ToolContext) -> str:
        parent = context.task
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
                    # Read at its run's next step, or refused when the run ends first; still
                    # unread after `READ_WITHIN_SECONDS`, it stays queued for that next step.
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(asyncio.shield(steered.taken), READ_WITHIN_SECONDS)
            except HandedOver:
                # It asked for Take over before it read the words: they are dropped, as Grok
                # Bot drops a steer not yet delivered when a hand-over ends its turn.
                return tool_error(_not_sent(child.id))
            except CorrectionRefused:
                steered = None
            if steered is None and (again := tasks.find(self.database, child.id)):
                if tasks.terminal(again):
                    return tool_error(_FINISHED)
                if waits.on_hand_back(again.status, again.wait_reason):
                    return tool_error(_not_sent(child.id))
            if steered is None:
                # Not running in this engine now (waiting, or queued): it starts again with the
                # words in its history, its instruction as it was so it reads them once.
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
        # The Subagent named, of any turn of the conversation, else this task's own.
        shown = (
            [found for c in selected if (found := tasks.find(self.database, c.id))]
            if child_id
            else tasks.children(self.database, parent.id)
        )
        checked = name == "CheckSubagent"
        if checked:
            # Results Atlas has read itself are not delivered again as a batch's message.
            subagent_reports.mark_reported(
                self.database, [c.id for c in shown if tasks.terminal(c)]
            )
        return json.dumps({"children": [self._view(parent, c, steps=checked) for c in shown]})

    def _permitted(
        self, subagent_type: SubagentType, readonly: bool, parent: tasks.Task, context: ToolContext
    ) -> frozenset[str]:
        return subagent_tools(
            self.database, subagent_type, readonly=readonly, parent=parent, offered=context.offered
        )

    def _of_the_conversation(self, parent: tasks.Task) -> list[tasks.Task]:
        """Every Subagent a task of `parent`'s conversation started, oldest first: a workstream
        outlasts the reply that began it."""
        return [
            child
            for task in tasks.list_tasks(self.database, parent.session_id)
            if task.parent_id is None or task.id == parent.id
            for child in tasks.children(self.database, task.id)
        ]

    def _stopped(self, args: JsonObject, ours: list[tasks.Task], selected: list[tasks.Task]) -> str:
        """Stop the Subagent named, or with `all` every one of the conversation, with what each
        started; what stopped, what had already finished and what could not be stopped."""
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
            # A helper under it waiting on Hand back stays, and so does it, waiting on that one.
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
        return json.dumps({**outcome, "message": _held_by_the_user(held)} if held else outcome)

    async def _start(
        self,
        args: JsonObject,
        context: ToolContext,
        parent: tasks.Task,
        children: list[tasks.Task],
    ) -> str:
        policy = config.execution_policy()
        depth, ancestor = 1, parent
        while ancestor.parent_id:
            found = tasks.find(self.database, ancestor.parent_id)
            assert found is not None
            ancestor, depth = found, depth + 1
        if depth > policy.delegation_depth:
            return tool_error("This task has reached the configured delegation depth.")
        started = _started(args, context.offered)
        if isinstance(started, str):
            return tool_error(started)
        subagent_type, description, prompt, readonly = started
        if subagent_type == "computerUse" and not has_browser():
            return tool_error(_NO_BROWSER)
        if subagent_type in ONLY_IN_CHAT and (refused := self._not_here(parent, context)):
            return tool_error(refused)
        resumed = self._resumed(args.get("resume"), subagent_type, parent)
        if isinstance(resumed, str):
            return tool_error(resumed)
        if resumed is not None:
            if "readonly" in args and readonly != bool(resumed.readonly):
                return tool_error("A resumed Subagent keeps its readonly setting; start a new one.")
            readonly = bool(resumed.readonly)
        media = _media(args.get(MEDIA), subagent_type)
        if isinstance(media, str):
            return tool_error(media)
        if subagent_type == "computerUse" and (driving := self._driving(parent, resumed)):
            return tool_error(
                f"computerUse Subagent {driving.id} is already working in this task's browser; "
                "only one runs at a time. Steer it with MessageSubagent, or start this once it "
                "finishes."
            )
        permitted = self._permitted(subagent_type, readonly, parent, context)
        lacks = _lacks(prompt, subagent_type, readonly, context.offered - permitted)
        key = parent.id + ":" + context.tool_call_id
        previous = tasks.delegated(self.database, key)
        if previous:
            return json.dumps(self._view(parent, previous))
        if len(children) >= policy.children_per_task:
            return tool_error("This task has reached its child limit; use existing child results.")
        queued = task_counts.ready(self.database)
        if queued >= policy.queued_tasks:
            return tool_error("The profile task queue is full; wait for existing work to finish.")
        session_id = resumed.session_id if resumed else uuid.uuid4().hex
        self.start(
            session_id,
            prompt,
            trigger="job",
            toolset="child",
            instructions=assignment.instructions(self.database, parent, prompt),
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
        logger.info(
            "Subagent %s %s for parent %s %s",
            subagent_type,
            child.id,
            parent.id,
            "resumed" if resumed else "started",
        )
        subagent_reports.queue_subagent(self.database, child.id, batch=parent.epoch)
        if args.get("run_in_background", True) is not False:
            return json.dumps({**self._view(parent, child), **lacks})
        child = await self._waited(child, policy.subagent_wait_seconds)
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
        if child.status in TASKS.group("not_done"):
            # Waited for, so the step says it didn't finish, as one the user stopped does.
            said = "was stopped" if child.status == "stopped" else "failed"
            return tool_error(
                f"The Subagent {said} before it finished.", **self._view(parent, child), **lacks
            )
        return json.dumps({**self._view(parent, child), **lacks})

    def _past_a_stop(self, parent: tasks.Task, prompt: str) -> str | None:
        """Why the brief `prompt` passes a stop the user hasn't answered (`deck_stops`), in the
        user's own chat, where they are there to answer it; else None."""
        if parent.parent_id or not kind_of(parent.toolset, parent.subagent_type).users_chat:
            return None
        return deck_stops.unapproved_build(
            prompt, active_messages(self.database, parent.session_id)
        )

    def _not_here(self, parent: tasks.Task, context: ToolContext) -> str | None:
        """Why a userComputerUse Subagent can't start from `parent`; None when it can: only in
        the user's own chat (never a routine, round, Wake-up or Open item's check), and only
        while a computer with Apps switched on is on the device line."""
        root = tasks.root(self.database, parent)
        if not kind_of(root.toolset, root.subagent_type).users_chat:
            return (
                "userComputerUse runs only in a chat with the user, who is there to confirm "
                "what it does on their computer."
            )
        if not switched_on_somewhere(context, USERS_APPS):
            return (
                "Apps isn't switched on for any of the user's computers Atlas can reach now. "
                f"They can switch it on in Atlas on their Mac ({mac_app_tile('Apps')}), "
                "with Atlas running there."
            )
        return None

    def _driving(self, parent: tasks.Task, resumed: tasks.Task | None) -> tasks.Task | None:
        """The computerUse Subagent still working in `parent`'s browser, other than one being
        resumed: only one drives a task's browser at a time, as one drives Grok Bot's desktop."""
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
        """The finished Subagent a start continues, or why it can't; None for a new one. It may be
        one any task of `parent`'s conversation started, as a workstream outlasts the reply that
        began it, and is continued as its own session's latest task, of its own type."""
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
        """`child` once it finishes, waits (on the user: a sign-in, a card, an answer) or gives
        its work back after running (a restart's yield), or as it stands `seconds` later."""
        # real clock: a time limit on waiting for the Subagent
        deadline, queued = time.monotonic() + seconds, child.epoch
        while (
            not tasks.terminal(child)
            and not (child.status == "waiting" and child.wait_reason != "children")
            and not (child.status == "ready" and child.epoch > queued)
            and time.monotonic() < deadline  # real clock: a time limit on waiting for the Subagent
        ):
            await asyncio.sleep(0.2)  # noqa: TID251 - polls a state that nothing signals
            found = tasks.find(self.database, child.id)
            assert found is not None
            child = found
        return child

    def _view(self, parent: tasks.Task, child: tasks.Task, *, steps: bool = False) -> JsonObject:
        """What Atlas reads of a Subagent; with `steps`, its most recent steps too."""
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
        return {
            **recent,
            "subagent_id": child.id,
            "subagent_type": child.subagent_type or "executor",
            "readonly": bool(child.readonly),
            "description": child.description,
            "status": child.status,
            "worked_for": worked_for(self.database, child, self.now()),
            "result": task_sources.report(
                self.database, parent, "child result " + child.id, child.result, now=self.now()
            )
            if not child.superseded
            else "Superseded by the user’s correction.",
            "superseded": child.superseded,
            "wait_reason": child.wait_reason,
            "blocker": child_blocker(self.database, child),
            "source_references": source_values(references),
        }


def subagent_tools(
    database: sqlite3.Connection,
    subagent_type: SubagentType,
    *,
    readonly: bool,
    parent: tasks.Task,
    offered: frozenset[str],
) -> frozenset[str]:
    """The tools a Subagent of `subagent_type` gets (`registry.subagent_tools`), given what
    `parent` was `offered`, whether a paid quote covers its family and whether a command can run
    (`_runs_commands`)."""
    facts = ToolFacts(
        parent_offered=offered,
        paid=bool(sales_quotes.accepted(database, parent)),
        runs_commands=_runs_commands(database),
        readonly=readonly,
    )
    return kind_subagent_tools(kind_of("child", subagent_type, subagent=True), facts)


def _runs_commands(database: sqlite3.Connection) -> bool:
    """Whether a command has somewhere to run: a cloud computer, or one of the user's
    registered computers with Commands switched on, where Shell takes its machineId. With
    neither, a helper offered Shell only spends a call learning it
    can't run one (issue 74 of `.scratch/verification-2026-11-03/issues/`); Grok Bot's
    helpers always have their computer."""
    return config.has_cloud_computer() or bool(devices.with_connector(database, _MAC_COMMANDS))


def _media(given: object, subagent_type: SubagentType) -> list[Picture] | str:
    """The pictures and videos a Subagent sees with its prompt, as `subagents` read them; or why
    they can't go: a video goes only to a video Subagent, which needs one and its model."""
    media = [
        Picture(str(each["media_type"]), str(each["data"]))
        for each in cast(list[JsonObject], given or [])
    ]
    videos = [each for each in media if each.media_type.startswith("video/")]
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
    """A step's status as `CheckSubagent` reads it: one still started in a Subagent that stopped
    or failed was cut off by it, not running."""
    if step["status"] == "started" and child.status in TASKS.group("not_done"):
        return child.status
    return str(step["status"])


# computerUse drives the cloud computer's browser, which a profile without one doesn't have.
_NO_BROWSER = (
    "This profile has no cloud computer, so there is no browser for a computerUse Subagent: "
    "Atlas can't open a website or a sign-in page here."
)

_FINISHED = "That Subagent has finished: continue it with Task and resume."

# The steps `CheckSubagent` shows of each Subagent: Grok Bot's "recent actions".
_RECENT_STEPS = 5

# A hand-over ends only on the user's press (Hand back, Skip, I'm done, or closing the Screen),
# as Grok Bot's ends only on its "button", "viewer-closed" or "dismissed"
# (~/code/grok-re/updates-2026-11-13/server/work/host-656edf6/src__shared__box__forever-box.ts:2):
# a Subagent waiting on it takes no message and no stop from the chat, refused in the words of
# Grok Bot's "not-running" answer (`sand-subagent-management-tools.ts:33-38`). Live run
# 2026-11-17-07-41-04-32650: a message woke such a Subagent and its card went.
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


def _started(
    args: JsonObject, offered: frozenset[str]
) -> tuple[SubagentType, str, str, bool] | str:
    """The type, title, prompt and readonly of a Subagent to start, or why it is refused: an
    assignment handing work to a coding job (`_hands_off_code`, the parent having `offered` it), or
    readonly for any but an executor."""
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
    readonly = args.get("readonly", False)
    if not isinstance(readonly, bool):
        return "readonly must be true or false."
    if handed := _hands_off_code(prompt, offered):
        return handed
    if readonly and subagent_type != "executor":
        return "Only an executor is started readonly."
    return subagent_type, description.strip(), prompt.strip(), readonly


# A tool's name, as Grok Bot tells one from a word: two capitalised parts or more (SendEmail).
_TOOL_SHAPED = re.compile(r"^[A-Z][a-z0-9]+[A-Z][A-Za-z0-9]*$")


def _hands_off_code(prompt: str, offered: frozenset[str]) -> str | None:
    """Why an assignment naming CodingAgent, which the parent has and no Subagent does, starts no
    Subagent: handing work to a coding job is the parent's own step, and a helper sent to make it
    only hunts for the tool (ticket 31's executor looked it up nine times and wrote a brief to the
    home folder). None for any other assignment."""
    if CODING_AGENT not in offered or not re.search(rf"\b{CODING_AGENT}\b", prompt):
        return None
    return (
        f"No Subagent was started: a coding job is yours to launch. Call {CODING_AGENT} launch "
        "yourself, with the whole task in its prompt; the coding agent does its own looking."
    )


def _lacks(
    prompt: str, subagent_type: SubagentType, readonly: bool, withheld: frozenset[str]
) -> dict[str, str]:
    """Grok Bot's dispatch notice, as `notice`: the `withheld` tools (the parent's that the
    Subagent lacks) its prompt names, each with why it lacks it, and that the parent does those
    steps; {} when the prompt names none."""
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
