"""Compression: a session about to send too large a request has the messages before its recent tail
summarized in place (docs/adr/2026-10-09-compression-rewrites-a-session-in-place.md).

Follows Hermes's in-place compaction (commit 517b5e1); see THIRD_PARTY_NOTICES.md."""

import asyncio
import hashlib
import json
import logging
import sqlite3
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import assert_never

from atlas.config import Effort, execution_policy, rep_timezone, token_trials
from atlas.harness import code_run
from atlas.harness.browser_history import enabled as browser_history_enabled
from atlas.harness.compression_text import (
    COMPACT_SUMMARIZER_INSTRUCTIONS,
    CURRENT_TASK,
    FIRST_SUMMARY_REQUEST,
    LEGACY_RELOAD_LOADED,
    LOADED_SKILLS,
    RELOAD_LOADED,
    SOURCE_LINES,
    SUMMARIZER_INSTRUCTIONS,
    SUMMARY_END_MARKER,
    SUMMARY_PREFIX,
    SUMMARY_TARGET,
    UPDATED_SUMMARY_REQUEST,
)
from atlas.harness.messages import well_formed
from atlas.harness.openai_transport import (
    ContextOverflow,
    InputTooLarge,
    ModelError,
    ModelReply,
    ModelRequest,
    OpenAITransport,
)
from atlas.harness.prune import pruned, saves_chars
from atlas.harness.request_size import input_tokens
from atlas.harness.skill_loads import skill_loads
from atlas.harness.summary_sources import anchors, sample
from atlas.harness.tool_disclosure import apply_disclosures
from atlas.source_evidence import tool_result
from atlas.source_refs import merged_sources
from atlas.store import reactions, task_directions, tasks
from atlas.store.chat_lifecycles import CompactionOutcome
from atlas.store.db import transaction
from atlas.store.frozen_prompts import (
    freeze_system_prompt,
    frozen_system_prompt,
    frozen_tool_catalog,
    frozen_tools,
)
from atlas.store.sessions import (
    Message,
    StoredMessage,
    active_history,
    compact,
    model_task_context,
    set_model_texts,
)
from atlas.store.usage import last_model_call, record_usage
from atlas.text_security import redact
from atlas.tools.registry import SEND_TO_USER, DeviceLine, available_skill_names, from_others

logger = logging.getLogger(__name__)

CHARS_PER_TOKEN = 4
PRUNE_TARGET = 0.8
TAIL_TOKENS = 25_000
TAIL_CEILING_TOKENS = TAIL_TOKENS * 3 // 2
MESSAGE_CHARS = 6_000
MESSAGE_HEAD_CHARS = 4_000
MESSAGE_END_CHARS = 1_500
TOOL_ARGUMENTS_CHARS = 1_500
SUMMARY_INPUT_CHARS = 400_000
SUMMARY_RATIO = 0.20
SUMMARY_MIN_TOKENS = 2_000
SUMMARY_MAX_TOKENS = 10_000
SUMMARY_ANSWER_TOKENS = 16_000
ASYNC_COMPACTION_RATIO = 0.70

# The last message of a compaction that reuses the run's own request as its start: everything above
# it is the conversation to checkpoint, and the rules the summarizer's own system prompt would carry
# come with it.
PREFIX_SUMMARY_REQUEST = """\
Pause the work. Do not call tools or continue any task. Everything above this message, up to \
and including message {last}, is the conversation to checkpoint, and an earlier checkpoint may \
open it. Reply with the checkpoint only.

{rules}

{current}Atlas attaches the source message ids after your checkpoint as `[source message_id=N]` \
lines: never invent an id, and say "earlier in this chat" when pointing at something older.

{target}"""

type PromptBuilder = Callable[[str], str]


@dataclass(frozen=True)
class CompressionRevision:
    summary_id: int | None
    epoch: int | None = None
    owner: str | None = None
    status: str | None = None
    stopped: bool = False
    superseded: bool = False
    instruction: str = ""
    rep_directions: tuple[str, ...] = ()


@dataclass(frozen=True)
class CompressionPlan:
    """What compressing a session now would summarize: the active messages before its recent
    tail, oldest first, and the summary of an earlier compression, which is folded in."""

    previous_summary: StoredMessage | None
    compacted: Sequence[StoredMessage]
    revision: CompressionRevision | None = None
    trigger: str = "threshold"
    input_tokens: int = 0
    limit: int = 0


@dataclass(frozen=True)
class Compaction:
    """A finished compression: the session's rebuilt system prompt, and the newest message the
    user sees that it compacted."""

    instructions: str
    compacted_through: int


@dataclass(frozen=True)
class PreparedCompaction:
    """A summary written ahead of its use: the plan it covers and the model's reply, held until
    `Compressor.apply_prepared` rewrites the session."""

    plan: CompressionPlan
    reply: ModelReply
    boundary: str
    started: float
    archived_path: str | None = None


class Compressor:
    """Compresses one profile's sessions in place when their requests grow too large."""

    def __init__(
        self,
        connection: sqlite3.Connection,
        transport: OpenAITransport,
        *,
        threshold_tokens: int,
        effort: Effort,
        clock: Callable[[], datetime],
        rebuild_prompt: PromptBuilder,
        devices: DeviceLine | None = None,
    ) -> None:
        self._connection = connection
        self._transport = transport
        self._threshold = threshold_tokens
        self._effort: Effort = effort
        self._clock = clock
        self._rebuild_prompt = rebuild_prompt
        self._devices = devices

    def plan(
        self, session_id: str, *, overflowed: bool = False, request: ModelRequest | None = None
    ) -> CompressionPlan | None:
        """What to compress before the session's next model call; None to send it as it is. Due when
        the next request's estimated input reaches the threshold, or whatever its size when
        `overflowed` (OpenAI refused it as larger than the model's window). None too when nothing
        before the recent tail is left to summarize."""
        history = active_history(self._connection, session_id)
        estimated = self._next_request_tokens(session_id, history, request)
        limit = self._limit(request)
        if not overflowed and estimated < limit:
            return None
        plan = _plan(history)
        return (
            replace(
                plan,
                revision=self._revision(session_id),
                trigger="overflow" if overflowed else "threshold",
                input_tokens=estimated,
                limit=limit,
            )
            if plan
            else None
        )

    def plan_early(
        self, session_id: str, *, request: ModelRequest | None = None
    ) -> CompressionPlan | None:
        """What to summarize ahead of time: the plan, once the next request's estimated input is
        past `ASYNC_COMPACTION_RATIO` of the limit but short of it, where `plan` takes over."""
        history = active_history(self._connection, session_id)
        estimated = self._next_request_tokens(session_id, history, request)
        limit = self._limit(request)
        if estimated < int(limit * ASYNC_COMPACTION_RATIO) or estimated >= limit:
            return None
        plan = _plan(history)
        if plan is None:
            return None
        return replace(
            plan,
            revision=self._revision(session_id),
            trigger="early",
            input_tokens=estimated,
            limit=limit,
        )

    def _limit(self, request: ModelRequest | None) -> int:
        capacity = (
            self._transport.usable_tokens(request.answer_tokens, 16_000)
            if request
            else self._threshold
        )
        return min(self._threshold, capacity)

    def try_prune(self, session_id: str, plan: CompressionPlan) -> bool:
        """Trim old tool outputs in place when that alone brings the session well below `plan.limit`
        without a summary call."""
        started = time.monotonic()  # real clock: measures how long pruning took
        if not self._pruned_instead(session_id, plan):
            return False
        self._diagnostic(self._boundary(session_id, plan), "pruned", started)
        return True

    async def compress(self, session_id: str, plan: CompressionPlan) -> Compaction | None:
        """Summarize the plan's messages with the model, then rewrite the session. Raises ModelError
        when the call fails or writes nothing, leaving the session as it was. In one transaction the
        plan's messages and any earlier summary become compacted, the new summary is stored ahead of
        the messages still active, and the rebuilt system prompt is frozen."""
        started = time.monotonic()  # real clock: measures how long the compression took
        if self._pruned_instead(session_id, plan):
            self._diagnostic(self._boundary(session_id, plan), "pruned", started)
            return None
        prepared = await self.prepare(session_id, plan, reuse_prefix=plan.trigger == "early")
        return self.apply_prepared(session_id, prepared) if prepared else None

    async def prepare(
        self, session_id: str, plan: CompressionPlan, *, reuse_prefix: bool = True
    ) -> PreparedCompaction | None:
        """The model's summary of the plan, written without touching the session's messages, so it
        can be made while the run goes on. Raises ModelError when the call fails; None when the
        session is gone."""
        started = time.monotonic()  # real clock: measures how long the compression took
        boundary = self._boundary(session_id, plan)
        if not self._connection.execute(
            "SELECT 1 FROM sessions WHERE id=?", (session_id,)
        ).fetchone():
            return None
        try:
            reply = await self._attempt_summary(session_id, plan, reuse_prefix=reuse_prefix)
        except ModelError:
            self._diagnostic(boundary, "rejected", started)
            raise
        archived_path: str | None = None
        if (
            self._devices is not None
            and not reply.truncated
            and not reply.tool_calls
            and reply.text.strip()
            and code_run.is_remote_code_session(self._connection, session_id)
        ):
            archived_path = await code_run.archive_compacted_segment_async(
                self._connection, session_id, plan.compacted, devices=self._devices
            )
        return PreparedCompaction(plan, reply, boundary, started, archived_path=archived_path)

    def apply_prepared(self, session_id: str, prepared: PreparedCompaction) -> Compaction | None:
        """Rewrite the session with a prepared summary: in one transaction the plan's messages and
        any earlier summary become compacted, the summary is stored ahead of the messages still
        active (those added since the plan was made stay, word for word), and the rebuilt system
        prompt is frozen. None, leaving the session as it was, when it is gone or the plan went
        stale (a correction or a change of the task since); raises ModelError when the summary is
        unusable."""
        plan, reply, boundary, started = (
            prepared.plan,
            prepared.reply,
            prepared.boundary,
            prepared.started,
        )
        if not self._connection.execute(
            "SELECT 1 FROM sessions WHERE id=?", (session_id,)
        ).fetchone():
            return None
        now = self._clock().timestamp()
        record_usage(
            self._connection,
            session_id,
            task="compression_summary",
            model=reply.model,
            usage=reply.usage,
            call_id=reply.call_id,
            now=now,
        )
        compacted = [*([plan.previous_summary] if plan.previous_summary else []), *plan.compacted]
        ids = {stored.id for stored in compacted}
        active = active_history(self._connection, session_id)
        if not ids <= {stored.id for stored in active} or (
            plan.revision and plan.revision != self._revision(session_id)
        ):
            self._diagnostic(boundary, "stale", started)
            return None
        tail = [stored for stored in active if stored.id not in ids and not stored.message.summary]
        try:
            if reply.truncated:
                raise ModelError("Compression summary was truncated. Original history retained.")
            body, sent = summary_body(
                session_id, plan, reply, tail=tail, available=available_skill_names()
            )
        except ModelError:
            self._diagnostic(boundary, "rejected", started)
            raise
        if archived := (
            prepared.archived_path
            or code_run.archive_compacted_segment(self._connection, session_id, plan.compacted)
        ):
            body += (
                f"\nFull pre-compaction transcript archived at {archived} "
                "(inspect with CodeRead if exact earlier output is needed)."
            )
            sent = f"{SUMMARY_PREFIX}\n{body}\n\n{SUMMARY_END_MARKER}"
        instructions = self._rebuild_prompt(session_id)
        with transaction(self._connection):
            if plan.revision and plan.revision != self._revision(session_id):
                self._diagnostic(boundary, "stale", started)
                return None
            compact(
                self._connection,
                session_id,
                [stored.id for stored in compacted],
                Message(
                    "user",
                    body,
                    api_content=sent,
                    source_refs=merged_sources(
                        [stored.message.source_refs for stored in compacted]
                    ),
                ),
                now=now,
            )
            freeze_system_prompt(self._connection, session_id, instructions)
            after = (
                max(0, plan.input_tokens - _tokens(stored.message for stored in compacted))
                + len(sent.encode()) // 4
            )
            self._diagnostic(boundary, "applied", started, after)
        return Compaction(instructions, max(stored.id for stored in plan.compacted))

    def _pruned_instead(self, session_id: str, plan: CompressionPlan) -> bool:
        if plan.trigger == "overflow":
            return False
        compacted = {stored.id for stored in plan.compacted}
        tail = [
            stored
            for stored in active_history(self._connection, session_id)
            if stored.id not in compacted and not stored.message.summary
        ]
        shorter = pruned(
            session_id,
            plan.compacted,
            tail,
            now=self._clock().timestamp(),
            browser_history=browser_history_enabled(self._connection, session_id),
        )
        after = plan.input_tokens - saves_chars(plan.compacted, shorter) // CHARS_PER_TOKEN
        effective = plan.limit if plan.limit > 0 else self._threshold
        if not shorter or after >= PRUNE_TARGET * effective:
            return False
        with transaction(self._connection):
            if plan.revision and plan.revision != self._revision(session_id):
                return False
            set_model_texts(self._connection, session_id, shorter)
        return True

    def _boundary(self, session_id: str, plan: CompressionPlan) -> str:
        authority = (
            (plan.revision.instruction, plan.revision.rep_directions)
            if plan.revision and plan.revision.epoch is not None
            else ()
        )
        return hashlib.sha256(
            json.dumps(
                [
                    session_id,
                    model_task_context.get(),
                    [stored.id for stored in plan.compacted],
                    plan.previous_summary.id if plan.previous_summary else None,
                    authority,
                ]
            ).encode()
        ).hexdigest()

    def _diagnostic(
        self,
        boundary: str,
        outcome: CompactionOutcome,
        started: float,
        after: int | None = None,
    ) -> None:
        # real clock: measures how long the compression took
        duration = int((time.monotonic() - started) * 1000)
        with transaction(self._connection):
            self._connection.execute(
                "UPDATE compaction_attempts SET outcome=?,after_tokens=COALESCE(?,after_tokens),"
                "duration_ms=? WHERE boundary=?",
                (outcome, after, duration, boundary),
            )
        logger.info(
            "compression boundary=%s outcome=%s duration_ms=%s after_tokens=%s",
            boundary,
            outcome,
            duration,
            after,
        )

    async def _attempt_summary(
        self, session_id: str, plan: CompressionPlan, *, reuse_prefix: bool = False
    ) -> ModelReply:
        scope = tasks.find(self._connection, model_task_context.get() or "")
        boundary = self._boundary(session_id, plan)
        policy = execution_policy()
        row = self._connection.execute(
            "SELECT attempts FROM compaction_attempts WHERE boundary=?", (boundary,)
        ).fetchone()
        attempts = row[0] if row else 0
        while attempts < policy.compression_attempts:
            if scope and not tasks.owned(self._connection, scope, now=self._clock().timestamp()):
                raise ModelError("Task execution changed while preparing compression.")
            attempts += 1
            with transaction(self._connection):
                self._connection.execute(
                    "INSERT INTO compaction_attempts (boundary,session_id,task_id,attempts,outcome,"
                    "model,before_tokens,updated_at,trigger,coverage_count) "
                    "VALUES (?,?,?, ?,'started',?,?,?,?,?) "
                    "ON CONFLICT(boundary) DO UPDATE SET attempts=excluded.attempts,"
                    "outcome='started',"
                    "updated_at=excluded.updated_at",
                    (
                        boundary,
                        session_id,
                        scope.id if scope else None,
                        attempts,
                        self._transport.model,
                        plan.input_tokens,
                        self._clock().timestamp(),
                        plan.trigger,
                        len(plan.compacted),
                    ),
                )
            try:
                reply = await (
                    self._summarize_reusing_prefix(session_id, plan)
                    if reuse_prefix
                    else self._summarize(plan)
                )
            except ModelError as error:
                with transaction(self._connection):
                    self._connection.execute(
                        "UPDATE compaction_attempts SET outcome='failed' WHERE boundary=?",
                        (boundary,),
                    )
                if not error.retryable:
                    raise
                if attempts >= error.most_tries(policy.compression_attempts, side=True):
                    raise
                await asyncio.sleep(policy.compression_retry_seconds * 2 ** (attempts - 1))  # noqa: TID251 - a retry's backoff after a failure
                continue
            with transaction(self._connection):
                self._connection.execute(
                    "UPDATE compaction_attempts SET outcome='summarized',after_tokens=? "
                    "WHERE boundary=?",
                    (len(reply.text) // 4, boundary),
                )
            return reply
        raise ModelError(
            "Compression retry budget exhausted. Reduce the input or explicitly continue."
        )

    def _revision(self, session_id: str) -> CompressionRevision:
        task_id = model_task_context.get()
        task = tasks.find(self._connection, task_id) if task_id else None
        last = self._connection.execute(
            "SELECT MAX(id) FROM messages WHERE session_id=? AND summary=1", (session_id,)
        ).fetchone()[0]
        if task is None:
            return CompressionRevision(last)
        root = tasks.root(self._connection, task)
        return CompressionRevision(
            last,
            task.epoch,
            task.owner,
            task.status,
            task.stop_requested,
            task.superseded,
            task.instruction,
            tuple(task_directions.rep_instructions(self._connection, root)),
        )

    def _next_request_tokens(
        self, session_id: str, history: Sequence[StoredMessage], request: ModelRequest | None = None
    ) -> int:
        last = last_model_call(self._connection, session_id, "run")
        if (
            last is None
            or last.model != self._transport.model
            or last.message_id is None
            or not _sent_next(last.message_id, history)
        ):
            if request is not None:
                return input_tokens(request)
            tools = frozen_tools(self._connection, session_id)
            prompt = frozen_system_prompt(self._connection, session_id) or ""
            fixed = (len(prompt) + len(json.dumps(tools))) // CHARS_PER_TOKEN
            return fixed + _tokens(stored.message for stored in history)
        usage = last.usage
        sent = usage.input_tokens + usage.cached_tokens + usage.cache_write_tokens
        estimate = self._connection.execute(
            "SELECT input_tokens FROM model_request_estimates WHERE message_id=? AND model=?",
            (last.message_id, self._transport.model),
        ).fetchone()
        since = (stored.message for stored in history if stored.id > last.message_id)
        added = max(0, usage.output_tokens - usage.reasoning_tokens) + _tokens(since)
        if estimate is not None and request is not None:
            added = max(added, input_tokens(request) - estimate[0])
        return sent + added

    def _summary_target(self, plan: CompressionPlan) -> str:
        size = int(_tokens(stored.message for stored in plan.compacted) * SUMMARY_RATIO)
        target = max(SUMMARY_MIN_TOKENS, min(size, SUMMARY_MAX_TOKENS))
        today = f"{self._clock().astimezone(rep_timezone() or UTC):%A, %B %d, %Y}"
        return SUMMARY_TARGET.format(tokens=f"{target:,}", today=today)

    async def _summarize_reusing_prefix(self, session_id: str, plan: CompressionPlan) -> ModelReply:
        """Summarize with the session's own system prompt, tools and messages as the request's
        start, so the provider's cache of what the run last sent serves it, and the instruction
        to write the checkpoint comes last. Falls back to `_summarize` when the session has no
        frozen prompt or the request is too large."""
        prompt = frozen_system_prompt(self._connection, session_id)
        if not prompt:
            return await self._summarize(plan)
        current = _current_task(plan.revision, 8_000)
        rules = (
            COMPACT_SUMMARIZER_INSTRUCTIONS
            if "compact_system_prompt" in token_trials()
            else SUMMARIZER_INSTRUCTIONS
        )
        asked = PREFIX_SUMMARY_REQUEST.format(
            rules=rules,
            current=current,
            target=self._summary_target(plan),
            last=plan.compacted[-1].id,
        )
        tools = frozen_tools(self._connection, session_id)
        speaks = any(tool.get("name") == SEND_TO_USER for tool in tools)
        raw_stored = [
            *([plan.previous_summary] if plan.previous_summary else []),
            *plan.compacted,
        ]
        projected = well_formed(
            [_addressed_for_prefix(stored) if speaks else stored.message for stored in raw_stored]
        )
        catalog = frozen_tool_catalog(self._connection, session_id)
        if catalog:
            projected = apply_disclosures(
                projected,
                catalog=catalog,
                eager_names={
                    str(tool["name"]) for tool in tools if isinstance(tool.get("name"), str)
                },
            )
        request = ModelRequest(
            prompt,
            [*projected, Message("user", asked)],
            self._effort,
            SUMMARY_ANSWER_TOKENS,
            tools,
            cache_scope=session_id,
            runs_own=False,
            calls_allowed=False,
        )
        try:
            return await self._transport.reply(request)
        except (ContextOverflow, InputTooLarge):
            return await self._summarize(plan)

    async def _summarize(self, plan: CompressionPlan) -> ModelReply:
        instructions = (
            COMPACT_SUMMARIZER_INSTRUCTIONS
            if "compact_system_prompt" in token_trials()
            else SUMMARIZER_INSTRUCTIONS
        )
        capacity = self._transport.usable_tokens(SUMMARY_ANSWER_TOKENS, 16_000)
        room = min(
            SUMMARY_INPUT_CHARS,
            max(1_000, capacity * 4 - len(instructions.encode()) - 4_000),
        )
        current = _current_task(plan.revision, room // 8)
        previous = redact(plan.previous_summary.message.content) if plan.previous_summary else ""
        if previous:
            previous = sample([previous], max(1_000, room // 4))
        turns = sample(
            [
                _turn(stored.message) + f"\n[source message_id={stored.id}]"
                for stored in plan.compacted
            ],
            max(1_000, room - len(previous) - len(current)),
        )
        if plan.previous_summary is None:
            asked = FIRST_SUMMARY_REQUEST.format(current=current, turns=turns)
        else:
            asked = UPDATED_SUMMARY_REQUEST.format(current=current, previous=previous, turns=turns)
        asked += "\n\n" + self._summary_target(plan)
        request = ModelRequest(
            instructions,
            [Message("user", asked)],
            self._effort,
            SUMMARY_ANSWER_TOKENS,
            cache_scope="compression_summary",
            runs_own=False,
        )
        return await self._transport.reply(request)


def _sent_next(reply: int, history: Sequence[StoredMessage]) -> bool:
    summary = next((stored.id for stored in history if stored.message.summary), 0)
    return summary < reply and any(stored.id == reply for stored in history)


def _plan(history: Sequence[StoredMessage]) -> CompressionPlan | None:
    previous = history[0] if history and history[0].message.summary else None
    messages = list(history[1:] if previous else history)
    start = _tail_start([stored.message for stored in messages])
    return CompressionPlan(previous, messages[:start]) if start > 0 else None


def _tool_call_owners(messages: Sequence[Message]) -> dict[str, int]:
    return {
        call.call_id: index
        for index, message in enumerate(messages)
        if message.role == "assistant"
        for call in message.tool_calls
        if call.call_id
    }


def _earliest_split_owner(
    tail: Sequence[Message], start: int, owners: Mapping[str, int]
) -> int | None:
    split = [
        owner
        for message in tail
        if message.role == "tool" and message.tool_call_id
        if (owner := owners.get(message.tool_call_id)) is not None and owner < start
    ]
    return min(split) if split else None


def _atomic_boundary(messages: Sequence[Message], start: int) -> int:
    """Keep every assistant `tool_calls` message grouped with all of its matching `tool` results
    so compaction never splits a tool-call turn across `compacted` and `tail`."""
    if start <= 0 or start >= len(messages):
        return max(0, min(start, len(messages)))
    owners = _tool_call_owners(messages)
    while start > 0:
        if messages[start].role == "tool":
            start -= 1
            continue
        split_owner = _earliest_split_owner(messages[start:], start, owners)
        if split_owner is None:
            break
        start = split_owner
    return start


def _tail_start(messages: Sequence[Message]) -> int:
    sizes = [_tokens([message]) for message in messages]
    start, kept = len(messages), 0
    while start > 0 and (start == len(messages) or kept + sizes[start - 1] <= TAIL_CEILING_TOKENS):
        start -= 1
        kept += sizes[start]
    latest_rep = max((i for i, m in enumerate(messages) if m.role == "user"), default=None)
    if start == 0 and latest_rep is not None:
        start = latest_rep
    start = _atomic_boundary(messages, start)
    if (
        latest_rep is not None
        and latest_rep < start
        and sum(sizes[latest_rep:]) <= TAIL_CEILING_TOKENS
    ):
        start = _atomic_boundary(messages, latest_rep)
    return start


def _tokens(messages: Iterable[Message]) -> int:
    chars = 0
    for message in messages:
        sent = message.content if message.api_content is None else message.api_content
        chars += len(sent) + sum(len(c.name) + len(c.arguments) for c in message.tool_calls)
        chars += sum(len(n.evidence) + len(n.trusted) + len(n.news) for n in message.notes)
    return chars // CHARS_PER_TOKEN


def _turn(message: Message) -> str:
    text = _elided(redact(message.content if message.api_content is None else message.api_content))
    match message.role:
        case "user":
            return f"[USER]: {text}"
        case "assistant":
            calls = "\n".join(
                f"  {call.name}({_cut(redact(call.arguments))})" for call in message.tool_calls
            )
            return f"[ATLAS]: {text}" + (f"\n[Tool calls:\n{calls}\n]" if calls else "")
        case "tool":
            evidence = tool_result(
                text,
                tool=message.tool_name,
                from_others=from_others(message.tool_name),
                call_id=message.tool_call_id,
                references=message.source_refs,
            )
            return f"[TOOL RESULT {message.tool_call_id or ''}]: {evidence}"
        case _:
            assert_never(message.role)


def _current_task(revision: CompressionRevision | None, budget: int) -> str:
    if revision is None or not revision.instruction:
        return ""
    task_lines = [f"[USER]: {_elided(redact(text))}" for text in revision.rep_directions]
    if revision.instruction not in revision.rep_directions:
        task_lines.insert(0, f"[TASK]: {_elided(redact(revision.instruction))}")
    return CURRENT_TASK.format(task=sample(task_lines, max(1_000, budget)))


def _elided(text: str) -> str:
    if len(text) <= MESSAGE_CHARS:
        return text
    left_out = len(text) - MESSAGE_HEAD_CHARS - MESSAGE_END_CHARS
    return (
        f"{text[:MESSAGE_HEAD_CHARS]}\n...[{left_out:,} characters left out]...\n"
        f"{text[-MESSAGE_END_CHARS:]}"
    )


def _cut(arguments: str) -> str:
    if len(arguments) <= TOOL_ARGUMENTS_CHARS:
        return arguments
    return arguments[: TOOL_ARGUMENTS_CHARS * 4 // 5] + "..."


def summary_body(
    session_id: str,
    plan: CompressionPlan,
    reply: ModelReply,
    *,
    tail: Sequence[StoredMessage] = (),
    available: frozenset[str] | None = None,
) -> tuple[str, str]:
    if reply.truncated:
        raise ModelError("Compression summary was truncated. Original history retained.")
    body = "\n".join(
        line
        for line in redact(reply.text.strip()).splitlines()
        if not line.startswith(LOADED_SKILLS)
    ).strip()
    if not body or reply.tool_calls or len(body.encode()) > 80_000:
        raise ModelError("Invalid or empty compression checkpoint. Original history retained.")
    references = json.dumps(
        {
            "session_id": session_id,
            "source_message_ids": [stored.id for stored in plan.compacted[:100]],
            "source_last_message_id": plan.compacted[-1].id,
        }
    )
    body += f"\n\n{SOURCE_LINES}\n" + anchors(plan.compacted)
    body += "\nRecover omitted details using ReadTranscript: " + references
    if loaded := dropped_skills(plan, tail=tail, available=available):
        body += f"\n\n{LOADED_SKILLS}{', '.join(loaded)}{RELOAD_LOADED}"
    sent = f"{SUMMARY_PREFIX}\n{body}\n\n{SUMMARY_END_MARKER}"
    original_chars = sum(
        len(stored.message.api_content or stored.message.content) for stored in plan.compacted
    )
    if original_chars > 16_000 and len(sent) >= original_chars * 0.8:
        raise ModelError(
            "Compression did not reduce the source sufficiently. Original history retained."
        )
    return body, sent


def _addressed_for_prefix(stored: StoredMessage) -> Message:
    """Match `conversation_notes._addressed` so prefix-reusing compaction sends the exact same
    user-message prefix bytes that live SendToUser chat turns cached."""
    message = stored.message
    shown = message.display_metadata
    if message.role != "user" or message.summary or shown.hidden or shown.from_atlas:
        return message
    sent = message.content if message.api_content is None else message.api_content
    return replace(message, api_content=reactions.addressed(stored.id, sent))


def dropped_skills(
    plan: CompressionPlan,
    *,
    tail: Sequence[StoredMessage] = (),
    available: frozenset[str] | None = None,
) -> list[str]:
    names: list[str] = []
    previous = plan.previous_summary.message.content if plan.previous_summary else ""
    for line in previous.splitlines():
        if not line.startswith(LOADED_SKILLS):
            continue
        for suffix in (RELOAD_LOADED, LEGACY_RELOAD_LOADED):
            if line.endswith(suffix):
                names += line.removeprefix(LOADED_SKILLS).removesuffix(suffix).split(", ")
                break
    names += [load.name for load in skill_loads(stored.message for stored in plan.compacted)]
    reloaded = {load.name for load in skill_loads(stored.message for stored in tail)}
    return [
        name
        for name in dict.fromkeys(names)
        if name and name not in reloaded and (available is None or name in available)
    ]
