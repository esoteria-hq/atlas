"""What a tool call may use of the run it belongs to (`ToolContext`), and the run's callbacks it
carries: looking at a picture, showing a step waiting, and the checks, reviews and delegation a call
goes through, and the run the call's decision reads (`run`). Auto Review's port takes the call it
checks (`ReviewedCall`) and answers `ReviewAnswer`, a failed review's (`review_failed`) naming
what failed (`ReviewFailure`): the model, or no reviewer in the run."""

import asyncio
import sqlite3
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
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
from atlas.store import execution_cards, run_kind, runs, tasks
from atlas.store.permission_levels import PermissionLevel
from atlas.store.run_kind import Run
from atlas.store.tasks import Task
from atlas.tools.proposed_cards import Proposal
from atlas.tools.services import (
    CloudComputerAccess,
    DeviceLine,
    PlanPictureMaker,
    ProviderAccess,
    SubscriptionWebSearch,
    Transcriber,
    WebSearch,
)

type JsonObject = dict[str, Any]
type MemoryWrites = Literal["full", "heard"]

REVIEW_FAILED = "An error occurred while reviewing this action. Please review it manually."

type ReviewFailure = Literal[
    "timed_out",
    "model_busy",
    "used_up_today",
    "allowance_used_up",
    "model_unavailable",
    "model_error",
    "unreadable",
    "no_reviewer",
]


@dataclass(frozen=True)
class ReviewedCall:
    """The call the run's reviewer checks: its tool and arguments, the effect Atlas gives it,
    the connected account it acts in (None for none), the tool's description, for a call through
    one of the user's apps or MCP servers that app's own tool (`APP_TOOL`'s shape), and for a
    command on the cloud computer the command as the reviewer reads a Shell call."""

    tool: str
    arguments: JsonObject
    effect: str
    account: str | None
    description: str
    app_tool: JsonObject | None = None
    command: JsonObject | None = None


@dataclass(frozen=True)
class ReviewAnswer:
    """What the reviewer said of a call: blocked or not, or `failed` (no verdict after every try),
    its reason and the sentence Always allow would save (None when it has none), everything it
    answered as kept, its record among the run's traced calls (`review_id`, `run_id`), and the
    user's rules, exactly as saved, that decided it (`applied_rules`)."""

    blocked: bool
    failed: bool
    reason: str
    proposed_allow_rule: str | None
    verdict: JsonObject
    review_id: str
    run_id: str | None
    applied_rules: tuple[str, ...] = ()


def review_failed(failure: ReviewFailure, *, review_id: str | None = None) -> ReviewAnswer:
    """The answer of a review that gave no verdict because of `failure`: neither blocked nor
    allowed, so the call comes to the user's card."""
    running = runs.current.get()
    return ReviewAnswer(
        blocked=False,
        failed=True,
        reason=REVIEW_FAILED,
        proposed_allow_rule=None,
        verdict={"decision": "REVIEW_FAILED", "reason": REVIEW_FAILED, "failure": failure},
        review_id=review_id or uuid.uuid4().hex,
        run_id=running.id if running else None,
    )


@dataclass(frozen=True)
class DispatchedCall:
    """The call dispatch is running, as its tool takes it (no card wording or retry fields), and
    whether the model asked for the user's approval after a block (`request_approval`)."""

    tool: str
    arguments: JsonObject
    asks_approval: bool


class LookFailed(Exception):
    """Looking at a picture failed; the message says why, in words for the model."""


class LookUnavailable(LookFailed):
    """No model here can look at any picture (a subscription with no key to send one on), so no
    look was tried: nothing about this picture failed."""


class Look(Protocol):
    """Asks the model about a picture, of any kind Atlas reads, in a side call of its own, and
    answers its words; the picture is prepared for the model on the way (`atlas.pictures`), so its
    media type is read from its bytes. Raises LookFailed, LookUnavailable when no model here can
    look at all."""

    def __call__(
        self, picture: Picture, question: str, *, rep_file: bool = False
    ) -> Awaitable[str]: ...


class WebExtractFailed(Exception):
    """Selecting verbatim excerpts from a web page failed; callers fall back to lexical ranking."""


class WebExcerpt(Protocol):
    """Selects 1-based verbatim block indices from a fetched web page for `purpose` in a fast side
    call. Raises WebExtractFailed when selection fails or is unavailable."""

    def __call__(
        self, purpose: str, blocks: Sequence[str], max_chars: int
    ) -> Awaitable[tuple[int, ...]]: ...


type Authorizer = Callable[[str, JsonObject, ToolContext], Awaitable[str | bool | None]]
type Delegator = Callable[[str, JsonObject, ToolContext], Awaitable[str]]
type ActionInspector = Callable[[str, JsonObject, ToolContext], Awaitable[JsonObject]]
type ActionReviewer = Callable[[str, JsonObject, ToolContext], Awaitable[str]]


class AutoReviewer(Protocol):
    """The run's Auto Review: the port Auto Review's gate asks about each call it checks
    (`auto_review_gate`). It never raises: an error, a timeout or an answer that isn't a verdict is
    a failed review, which brings the call to the user's card."""

    def __call__(self, call: ReviewedCall, context: "ToolContext") -> Awaitable[ReviewAnswer]: ...


class CardDesk(Protocol):
    """Applies the action decision on the card a call proposed (`proposed_cards`), for dispatch,
    which only captures the proposal and hands it here: the API's adapter decides the card when it
    is made and carries the decision out (`actions.apply_proposed`), with what only the API does
    after it (a typed "send it" decided on the approval desk, one reply card per thread, the
    Rolodex's followers, sends that went at once looked for)."""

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
    the permission gate bound the call to that account: the target that found it, the arguments it
    was found from, the account's id and what else the search found. Never the account's `Reach`,
    which carries the guards of the context that made it."""

    target: object
    arguments: JsonObject
    connection_id: str
    found: object


class CodingWireLookup(Protocol):
    def __call__(self, *, messages: bool) -> ModelWire | NoModel: ...


type CodeAdvisorPhase = Literal["plan", "working", "verify"]


@dataclass(frozen=True)
class CodeAdvisorReply:
    """Structured guidance and provenance returned by the read-only `CodeAdvisor` critic."""

    guidance: str
    model: str = ""
    effort: str = ""
    phase: CodeAdvisorPhase | None = None
    cross_family: bool = False


class CodeAdvisorPort(Protocol):
    """Consults a read-only reviewer model on the current Atlas Code session."""

    def __call__(
        self,
        question: str,
        *,
        context_note: str = "",
        phase: CodeAdvisorPhase | None = None,
    ) -> Awaitable[CodeAdvisorReply | str]: ...


class VoiceChannelDeliver(Protocol):
    """Delivers a `SendToUser(channel="voice:<call>")` update to an active voice call.

    Returns None when delivered, or a plain refusal reason when the call is closed or unreachable.
    """

    def __call__(self, session_id: str, channel: str, text: str, /) -> str | None: ...


@dataclass(frozen=True)
class ServiceContext:
    """External service ports a tool call may reach (providers, cloud computer, web, devices)."""

    providers: ProviderAccess | None = None
    cloud_computer: CloudComputerAccess | None = None
    web: WebSearch | None = None
    subscription_web: SubscriptionWebSearch | None = None
    # The user's ChatGPT plan, which makes pictures where no image model is set up.
    plan_pictures: PlanPictureMaker | None = None
    transcriber: Transcriber | None = None
    devices: DeviceLine | None = None
    look_at: Look | None = None
    extract_web: WebExcerpt | None = None
    # The API a new coding job's calls go through the model relay on; None where nothing asks before
    # a launch.
    coding_wire: CodingWireLookup | None = None
    # Read-only reviewer consultation for Atlas Code runs (`CodeAdvisor`).
    ask_advisor: CodeAdvisorPort | None = None
    # Delivers spoken-channel `SendToUser` updates to an active voice call (`VoiceCallRegistry`).
    deliver_voice_channel: VoiceChannelDeliver | None = None


@dataclass(frozen=True)
class RunContext:
    """Enclosing run, task, cancellation, step-waiting, and evidence provenance metadata."""

    trigger: str = ""
    tool_call_id: str = ""
    task: Task | None = None
    instruction_revision: str | None = None
    stopped: asyncio.Event | None = None
    waiting: StepWaiting | None = None
    # Returns once the calls before this one in its step have ended; only for a call that may run
    # beside others of its app (`side_by_side.saved_in_order`).
    turn: Callable[[], Awaitable[object]] | None = None
    evidence_sources: tuple[SourceRef, ...] = ()
    # Streams the next piece of what the call prints to its step, live (a CodeShell command's
    # output); called on the run's event loop. None where nothing shows it.
    emit_output: Callable[[str], None] | None = None


@dataclass(frozen=True)
class CatalogContext:
    """Offered tools, skill roots, and pinned tool catalog for the current run."""

    offered: frozenset[str] = frozenset()
    skill_roots: list[tuple[str, Path]] = field(default_factory=list[tuple[str, Path]])
    skill_refresh: dict[str, object] = field(default_factory=dict[str, object])
    tool_catalog: list[JsonObject] = field(default_factory=list[JsonObject])
    # Pinned definitions left out because no Mac on the line served them; a call runs once one does.
    left_out: tuple[JsonObject, ...] = ()


@dataclass(frozen=True)
class DecisionContext:
    """Shared action-decision, authorization, review, delegation, and dispatch callbacks."""

    delegate: Delegator | None = None
    routine_control: Delegator | None = None
    # None outside the API.
    card_desk: CardDesk | None = None
    dispatched: DispatchedCall | None = None
    authorize: Authorizer | None = None
    prepare_review: ActionReviewer | None = None
    inspect_action: ActionInspector | None = None
    auto_review: AutoReviewer | None = None
    authority_guard: Callable[[], None] | None = None


@dataclass(frozen=True)
class ActionContext:
    """Per-call bound connection, target, permission level, and review/evidence state."""

    provider_connection_ids: frozenset[str] | None = None
    permission_level: PermissionLevel | None = None
    action_connection_id: str | None = None
    review_required: bool = False
    target: Targeted | None = None
    reviewed_card_id: str | None = None
    reviewed_device_id: str | None = None
    action_evidence: JsonObject | None = None
    expected_evidence: str | None = None
    campaign_leads: dict[str, JsonObject] | None = None


@dataclass(frozen=True)
class ToolContext:
    """What a tool call may use of the run it belongs to."""

    session_id: str
    memory: MemoryStore
    database: sqlite3.Connection
    # Saves from work the user's words didn't start are heard, not kept
    # (docs/adr/2026-10-30-who-may-change-memory.md).
    memory_writes: MemoryWrites = "full"
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    services: ServiceContext = field(default_factory=ServiceContext)
    run_state: RunContext = field(default_factory=RunContext)
    catalog: CatalogContext = field(default_factory=CatalogContext)
    decision: DecisionContext = field(default_factory=DecisionContext)
    action: ActionContext = field(default_factory=ActionContext)

    @cached_property
    def run(self) -> Run:
        """The run this call belongs to, as every decision step reads it (`run_kind.Run`): built
        from the context's own task and decided card the first time it is read, so a context made
        or `replace`d with another task (a card carried out, a Subagent's) never reads a stale
        one."""
        return run_kind.of(
            self.database,
            self.run_state.task,
            decided_card=self.action.reviewed_card_id is not None,
        )

    @cached_property
    def asked_by_the_user(self) -> bool:
        """Whether the run is work the user asked for: their chat or Compose request or follow-up, a
        run of a routine they saved, or Atlas finishing either."""
        task = self.run_state.task
        if task is None:
            return self.run_state.trigger in {"chat", "compose"}
        database = self.database
        started = execution_cards.origin(database, tasks.root(database, task).id)
        if started.origin == "task_continuation" and started.continues_task_id:
            original = tasks.find(database, started.continues_task_id)
            if original is not None:
                started = execution_cards.origin(database, tasks.root(database, original).id)
        return started.origin in {"user_request", "routine", "task_continuation"}


async def no_reviewer(call: ReviewedCall, context: ToolContext) -> ReviewAnswer:
    """The reviewer of a run that has none (`AutoReviewer`): every review fails."""
    return review_failed("no_reviewer")
