"""What a tool call may use of the run it belongs to (`ToolContext`), and the run's callbacks it
carries: looking at a picture, showing a step waiting, and the checks, reviews and delegation a
call goes through, and the run the call's decision reads (`run`). The registry passes it to every
handler (`atlas.tools.registry`)."""

import asyncio
import sqlite3
from collections.abc import Awaitable, Callable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cached_property
from pathlib import Path
from typing import Any, Literal, Protocol

from atlas.coding_agent_kinds import NoModel
from atlas.memory.store import MemoryStore
from atlas.model_providers import ModelWire
from atlas.pictures import Picture
from atlas.source_refs import SourceRef
from atlas.store import execution_cards, run_kind, tasks
from atlas.store.permission_levels import PermissionLevel
from atlas.store.run_kind import Run
from atlas.store.tasks import Task
from atlas.tools.auto_review_calls import (
    DispatchedCall,
    ReviewAnswer,
    ReviewedCall,
    review_failed,
)
from atlas.tools.proposed_cards import Proposal

type JsonObject = dict[str, Any]
type MemoryWrites = Literal["full", "heard"]


class LookFailed(Exception):
    """Looking at a picture failed; the message says why, in words for the model."""


class Look(Protocol):
    """Asks the model about a picture, of any kind Atlas reads, in a side call of its own, and
    answers its words; the picture is prepared for the model on the way (`atlas.pictures`), so
    its media type is read from its bytes. `rep_file`: the picture is the user's own (a picture
    they sent, a page of their file), and the model is told so rather than that it is Atlas's
    screen. Raises LookFailed."""

    def __call__(
        self, picture: Picture, question: str, *, rep_file: bool = False
    ) -> Awaitable[str]: ...


type Authorizer = Callable[[str, JsonObject, ToolContext], Awaitable[str | bool | None]]
type Delegator = Callable[[str, JsonObject, ToolContext], Awaitable[str]]
type ActionInspector = Callable[[str, JsonObject, ToolContext], Awaitable[JsonObject]]
type ActionReviewer = Callable[[str, JsonObject, ToolContext], Awaitable[str]]


class AutoReviewer(Protocol):
    """The run's Auto Review: the port Auto Review's gate asks about each call it checks
    (`auto_review_gate`). It is asked about one call as the engine holds it (`ReviewedCall`: the
    tool, its arguments, the effect Atlas gives it, the account it acts in, the tool's
    description, an app's own tool, a command), in the run `context` belongs to. It answers one
    `ReviewAnswer`: ALLOW (neither blocked nor failed; the user's rules it applied, as saved), BLOCK
    (`blocked`, with its reason, the Allow rule it proposes and the rest of its verdict), or a
    failed review (`failed`: no verdict, `review_failed`). It never raises: an error, a timeout or
    an answer that isn't a verdict is a failed review, which brings the call to the user's card.

    No reviewer is one rule (`no_reviewer`): a run with none (no port, or no reviewer model for
    the port to reach) is a run whose every review fails, so a checked call waits on the user's
    card and never runs unchecked, and a send that could go now waits on its own card. Adapters:
    the model (`harness.auto_review_runs.RunReviews`) and, for tests, a scripted reviewer
    (`tests/fakes/scripted_reviewer.py`)."""

    def __call__(self, call: ReviewedCall, context: "ToolContext") -> Awaitable[ReviewAnswer]: ...


class CardDesk(Protocol):
    """Applies the action decision on the card a call proposed (`proposed_cards`), for dispatch,
    which only captures the proposal and hands it here: the API's adapter decides the card when
    it is made and carries the decision out (`actions.apply_proposed`), with what only the API
    does after it (a typed "send it" decided on the approval desk, one reply card per thread, the
    Rolodex's followers, sends that went at once looked for). It sits behind this port so the
    harness, which reaches tools through the registry, never imports what carrying a card out
    reaches (approvals, connections, integrations). Adapters: the API's
    (`api.proposed_cards.DeskCards`) and, for tests, a recording desk
    (`tests/fakes/recording_desk.py`). A run with none (a Rerun, a run the API didn't start)
    refuses a call that proposes a card."""

    def apply(self, proposal: Proposal, output: str, context: "ToolContext") -> Awaitable[str]:
        """The call's result, which said `output` of `proposal`, once the decision on its card is
        applied; `context` has a task. Raises what carrying out a card raises when the task's
        authority changes as it runs."""
        ...


class StepWaiting(Protocol):
    """Shows the step waiting while inside the block it returns: on a busy provider, or with
    `permission`, on macOS letting Atlas in on a Mac (`atlas.tools.on_the_mac`)."""

    def __call__(
        self,
        provider: str,
        reason: str,
        seconds: float,
        *,
        permission: Mapping[str, str] | None = None,
    ) -> AbstractContextManager[object]: ...


@dataclass(frozen=True)
class Targeted:
    """What a call's target found before the call ran (`call_targets`), kept for its handler once
    the permission gate bound the call to that account: the target that found it, the arguments
    it was found from, the account's id and what else the search found. Never the account's
    `Reach`, which carries the guards of the context that made it."""

    target: object
    arguments: JsonObject
    connection_id: str
    found: object


@dataclass(frozen=True)
class ToolContext:
    """What a tool call may use of the run it belongs to."""

    session_id: str
    # The run's memory store, which counts the run's failed memory consolidations.
    memory: MemoryStore
    # The profile's database, which the run reads and writes on the event loop.
    database: sqlite3.Connection
    # How the run's memory saves land: straight in the files (work the user's own words started),
    # or heard, not yet kept (work someone else's message started:
    # docs/adr/2026-10-30-who-may-change-memory.md). Only a
    # "full" run changes a Rolodex page outside a reading; the others leave a note.
    memory_writes: MemoryWrites = "full"
    # The providers that reach the user's connections (`atlas.integrations.providers.Providers`),
    # passed through by whoever starts the run; the harness never reaches outside services.
    providers: object | None = None
    # The user's cloud computer (`atlas.integrations.cloud_computer.CloudComputer`), passed through
    # the same way; None when the profile has none.
    cloud_computer: object | None = None
    # Web search and page reads (`atlas.integrations.tavily.Tavily`, searching through Perplexity
    # when the server has its key), passed through the same way; None when the server has no
    # Tavily key.
    web: object | None = None
    # Speech to text for a recording the user sent (`atlas.integrations.deepgram.Transcriber`),
    # passed through the same way; None when the server has no Deepgram key.
    transcriber: object | None = None
    # Atlas's own lookups (`atlas.integrations.blitz.Blitz`), passed through the same way; None
    # when the server has no Blitz key.
    blitz: object | None = None
    # What started the run ("chat", "compose", "job", "event", "round"); "" for a call outside
    # a run.
    trigger: str = ""
    # Asks the model about a picture in a side call (`Look`); None outside a run.
    look_at: Look | None = None
    # The time the run sees.
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    # The call being run, so what it proposes sits beside its step; set per call by the loop.
    tool_call_id: str = ""
    # The session's permitted tools, including deferred catalog names, so a result never points
    # the model at one it doesn't have; set per call by the loop.
    offered: frozenset[str] = frozenset()
    # Set when the user presses Stop: a tool waiting to try a busy provider again stops waiting.
    stopped: asyncio.Event | None = None
    # Told of each wait on a busy provider for as long as it lasts (the provider as the user knows
    # it, why in the user's words, the seconds), or on the Mac's permission, so the user sees it on
    # the step; set per call by the loop.
    waiting: StepWaiting | None = None
    # The user's Devices on the device line (`atlas.devices.devices.Devices`), passed through like
    # `providers`, so a tool can ask the user's Mac to read Notes or Messages.
    devices: object | None = None
    # The API a new coding job's calls go through the model relay on, for a coding agent that
    # speaks the Messages API too (on the Mac) or not, or why no model can serve them
    # (`OpenAITransport.coding_wire`); None where nothing asks before a launch (a Rerun), whose
    # relay still refuses each call.
    coding_wire: Callable[[bool], ModelWire | NoModel] | None = None
    task: Task | None = None
    instruction_revision: str | None = None
    delegate: Delegator | None = None
    authorize: Authorizer | None = None
    # Applies the decision on the card a call proposes (`CardDesk`); None outside the API.
    card_desk: CardDesk | None = None
    # Prepares the card a held call waits on (`action_review.prepare`, the API's one adapter);
    # None is a run with no preparer, which the action decision refuses to hold a call in.
    prepare_review: ActionReviewer | None = None
    authority_guard: Callable[[], None] | None = None
    provider_connection_ids: frozenset[str] | None = None
    campaign_leads: dict[str, JsonObject] | None = None
    routine_control: Delegator | None = None
    inspect_action: ActionInspector | None = None
    action_evidence: JsonObject | None = None
    expected_evidence: str | None = None
    # The call waits on its card: Needs approval, or a website input pressing a send button
    # (`action_context`); read by the tools and the card's checks, which hold it on that card.
    review_required: bool = False
    # The user's permission level for the account's action this call is, after Auto Review
    # (`permission_gate`); None for a call of no account's action or one that only reads.
    permission_level: PermissionLevel | None = None
    # The account whose action permission dispatch checked; source files keep the run's scope.
    action_connection_id: str | None = None
    # What the call's target found for that account, for its handler (`call_targets.Target.of`).
    target: Targeted | None = None
    reviewed_card_id: str | None = None
    reviewed_device_id: str | None = None
    skill_roots: list[tuple[str, Path]] = field(default_factory=list[tuple[str, Path]])
    skill_refresh: dict[str, object] = field(default_factory=dict[str, object])
    tool_catalog: list[JsonObject] = field(default_factory=list[JsonObject])
    # The pinned definitions the run left out as it started, because no Mac on the device line
    # served them (`frozen_prompt.on_the_line`); a call to one runs once a Mac serves it again.
    left_out: tuple[JsonObject, ...] = ()
    # Possible sources visible to the model, never evidence of which lines it actually used.
    evidence_sources: tuple[SourceRef, ...] = ()
    # The run's Auto Review, which checks a call that can change something before it runs
    # (`auto_review_gate`). None is no reviewer, whose every review fails (`no_reviewer`); a call
    # outside a run (no task) reaches no reviewer at all.
    auto_review: AutoReviewer | None = None
    # The call dispatch is running, set per call by dispatch, so a check made where its card
    # would run (`action_decision.when_a_card_is_made`) knows which call it is.
    dispatched: DispatchedCall | None = None

    @cached_property
    def run(self) -> Run:
        """The run this call belongs to, as every decision step reads it (`run_kind.Run`): built
        from the context's own task and decided card the first time it is read, so a context made
        or `replace`d with another task (a card carried out, a Subagent's) never reads a stale
        one."""
        return run_kind.of(self.database, self.task, decided_card=self.reviewed_card_id is not None)

    @cached_property
    def asked_by_the_user(self) -> bool:
        """Whether the run is work the user asked for: their chat or Compose request or follow-up,
        a run of a routine they saved, or Atlas finishing either. Only such work reaches the whole
        Mac with the Mac's file tools (`mac_files_own`)."""
        if self.task is None:
            return self.trigger in {"chat", "compose"}
        database = self.database
        started = execution_cards.origin(database, tasks.root(database, self.task).id)
        if started.origin == "task_continuation" and started.continues_task_id:
            original = tasks.find(database, started.continues_task_id)
            if original is not None:
                started = execution_cards.origin(database, tasks.root(database, original).id)
        return started.origin in {"user_request", "routine", "task_continuation"}


async def no_reviewer(call: ReviewedCall, context: ToolContext) -> ReviewAnswer:
    """The reviewer of a run that has none (`AutoReviewer`): every review fails."""
    return review_failed()
