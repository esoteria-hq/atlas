"""Compression: a session about to send too large a request has the messages before its recent
tail summarized in place (docs/adr/2026-10-09-compression-rewrites-a-session-in-place.md).

Follows Hermes's in-place compaction (commit 517b5e1): the protected tail and the summarizer's
view of the rest from `agent/context_compressor.py`, the prompt rebuilt at the boundary from
`agent/conversation_compression.py`, and the one-transaction rewrite from
`hermes_state_messages.py` `archive_and_compact`; see THIRD_PARTY_NOTICES.md.
"""

import asyncio
import hashlib
import json
import logging
import sqlite3
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import assert_never

from atlas.config import Effort, execution_policy, rep_timezone
from atlas.harness.browser_history import enabled as browser_history_enabled
from atlas.harness.compression_text import (
    CURRENT_TASK,
    FIRST_SUMMARY_REQUEST,
    LOADED_SKILLS,
    RELOAD_LOADED,
    SOURCE_LINES,
    SUMMARIZER_INSTRUCTIONS,
    SUMMARY_END_MARKER,
    SUMMARY_PREFIX,
    SUMMARY_TARGET,
    UPDATED_SUMMARY_REQUEST,
)
from atlas.harness.openai_transport import ModelError, ModelReply, ModelRequest, OpenAITransport
from atlas.harness.prune import pruned, saves_chars
from atlas.harness.request_size import input_tokens
from atlas.harness.skill_loads import skill_loads
from atlas.harness.summary_sources import anchors, sample
from atlas.source_evidence import tool_result
from atlas.source_refs import merged_sources
from atlas.store import task_directions, tasks
from atlas.store.chat_lifecycles import CompactionOutcome
from atlas.store.db import transaction
from atlas.store.frozen_prompts import freeze_system_prompt, frozen_system_prompt, frozen_tools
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
from atlas.tools.registry import from_others

logger = logging.getLogger(__name__)

# Hermes's rough count of the tokens in a text: four characters a token.
CHARS_PER_TOKEN = 4
# Pruning old tool results is enough, and no summary is written, when it brings the next request
# under this share of the threshold, so the request after it doesn't compress again at once.
PRUNE_TARGET = 0.8
# The recent messages kept verbatim: Hermes's tail of 25K tokens, which whole messages may
# overrun by half.
TAIL_TOKENS = 25_000
TAIL_CEILING_TOKENS = TAIL_TOKENS * 3 // 2
# Each compacted message as the summarizer reads it: a longer one keeps its start and its end.
MESSAGE_CHARS = 6_000
MESSAGE_HEAD_CHARS = 4_000
MESSAGE_END_CHARS = 1_500
TOOL_ARGUMENTS_CHARS = 1_500
# All of them together: about 100K tokens, well inside each configured model's best recall and
# under gpt-6-luna's 272K price step (Hermes caps any summary model at 160K characters).
SUMMARY_INPUT_CHARS = 400_000
# The summary's target length: a fifth of what it summarizes, from 2K to 10K tokens.
SUMMARY_RATIO = 0.20
SUMMARY_MIN_TOKENS = 2_000
SUMMARY_MAX_TOKENS = 10_000
# Room for the longest summary, before the transport's reasoning headroom. A summary cut off at
# the limit fails as a call, so it is never stored.
SUMMARY_ANSWER_TOKENS = 16_000

# Builds a session's system prompt afresh, for compression to freeze in place of the old one.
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


@dataclass(frozen=True)
class Compaction:
    """A finished compression: the session's rebuilt system prompt, and the newest message the
    rep sees that it compacted."""

    instructions: str
    compacted_through: int


class Compressor:
    """Compresses one profile's sessions in place when their requests grow too large.

    A request is due for compression once its input would reach `threshold_tokens`. The summary
    is a call to the model at `effort`; `rebuild_prompt(session_id)` builds the session's system
    prompt afresh (memory as it is on disk now, the session's own start date), and that prompt
    is frozen in place of the old one.
    """

    def __init__(
        self,
        connection: sqlite3.Connection,
        transport: OpenAITransport,
        *,
        threshold_tokens: int,
        effort: Effort,
        clock: Callable[[], datetime],
        rebuild_prompt: PromptBuilder,
    ) -> None:
        self._connection = connection
        self._transport = transport
        self._threshold = threshold_tokens
        self._effort: Effort = effort
        self._clock = clock
        self._rebuild_prompt = rebuild_prompt

    def plan(
        self, session_id: str, *, overflowed: bool = False, request: ModelRequest | None = None
    ) -> CompressionPlan | None:
        """What to compress before the session's next model call; None to send it as it is.

        Due when the next request's estimated input reaches the threshold, or whatever its size
        when `overflowed` (OpenAI refused it as larger than the model's window). None too when
        nothing before the recent tail is left to summarize.
        """
        history = active_history(self._connection, session_id)
        estimated = self._next_request_tokens(session_id, history, request)
        capacity = (
            self._transport.usable_tokens(request.answer_tokens, 16_000)
            if request
            else self._threshold
        )
        if not overflowed and estimated < min(self._threshold, capacity):
            return None
        plan = _plan(history)
        return (
            replace(
                plan,
                revision=self._revision(session_id),
                trigger="overflow" if overflowed else "threshold",
                input_tokens=estimated,
            )
            if plan
            else None
        )

    async def compress(self, session_id: str, plan: CompressionPlan) -> Compaction | None:
        """Summarize the plan's messages with the model, then rewrite the session.

        In one transaction the plan's messages and any earlier summary become compacted, the new
        summary is stored ahead of the messages still active, and the rebuilt system prompt is
        frozen. The summary call's usage is recorded as `compression_summary`. Raises ModelError
        when the call fails or writes nothing, leaving the session as it was.
        """
        started = time.monotonic()  # real clock: measures how long the compression took
        boundary = self._boundary(session_id, plan)
        if self._pruned_instead(session_id, plan):
            self._diagnostic(boundary, "pruned", started)
            return None
        try:
            reply = await self._attempt_summary(session_id, plan)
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
                now=now,
            )
            body, sent = _summary_body(session_id, plan, reply)
        except ModelError:
            self._diagnostic(boundary, "rejected", started)
            raise
        instructions = self._rebuild_prompt(session_id)
        with transaction(self._connection):
            if plan.revision and plan.revision != self._revision(session_id):
                self._diagnostic(boundary, "stale", started)
                return None
            compacted = [
                *([plan.previous_summary] if plan.previous_summary else []),
                *plan.compacted,
            ]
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
        """Prune the plan's old tool results instead of summarizing, when that brings the next
        request under PRUNE_TARGET of the threshold; whether it did. Never after OpenAI refused a
        request as too large: the estimate it would go by is what was wrong."""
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
        if not shorter or after >= PRUNE_TARGET * self._threshold:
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

    async def _attempt_summary(self, session_id: str, plan: CompressionPlan) -> ModelReply:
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
                reply = await self._summarize(plan)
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
        """The next request's input, estimated.

        From the session's last run call while its reply is still in the conversation and no
        compression came after it: everything it sent (uncached, cached and cache-write input),
        its output, which the next request resends as history, and the messages stored after
        its reply at four characters a token, a stopped reply among them (a call cut short
        records no usage), or with the request at hand what it adds since, if more. Otherwise (no
        call yet, an edit replaced its reply, or the session was compressed since) the whole
        request at four characters a token, or without one the frozen prompt, tools and history.
        A measured input is never raised to a character count (Hermes's usage anchor): encrypted
        reasoning, priced by OpenAI's own count, would read as several times its real size.
        """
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
            # An estimate saved by an earlier release priced ciphertext, so it can exceed this
            # request's while the messages since still grew it.
            added = max(added, input_tokens(request) - estimate[0])
        return sent + added

    async def _summarize(self, plan: CompressionPlan) -> ModelReply:
        capacity = self._transport.usable_tokens(SUMMARY_ANSWER_TOKENS, 16_000)
        room = min(
            SUMMARY_INPUT_CHARS,
            max(1_000, capacity * 4 - len(SUMMARIZER_INSTRUCTIONS.encode()) - 4_000),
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
        size = int(_tokens(stored.message for stored in plan.compacted) * SUMMARY_RATIO)
        target = max(SUMMARY_MIN_TOKENS, min(size, SUMMARY_MAX_TOKENS))
        today = f"{self._clock().astimezone(rep_timezone() or UTC):%A, %B %d, %Y}"
        asked += "\n\n" + SUMMARY_TARGET.format(tokens=f"{target:,}", today=today)
        request = ModelRequest(
            SUMMARIZER_INSTRUCTIONS,
            [Message("user", asked)],
            self._effort,
            SUMMARY_ANSWER_TOKENS,
            cache_scope="compression_summary",
        )
        return await self._transport.reply(request)


def _sent_next(reply: int, history: Sequence[StoredMessage]) -> bool:
    """The reply is still in the conversation, with no compression's summary written after it."""
    summary = next((stored.id for stored in history if stored.message.summary), 0)
    return summary < reply and any(stored.id == reply for stored in history)


def _plan(history: Sequence[StoredMessage]) -> CompressionPlan | None:
    previous = history[0] if history and history[0].message.summary else None
    messages = list(history[1:] if previous else history)
    start = _tail_start([stored.message for stored in messages])
    return CompressionPlan(previous, messages[:start]) if start > 0 else None


def _tail_start(messages: Sequence[Message]) -> int:
    """Where the recent tail kept verbatim starts: the newest messages that fit the tail's
    ceiling (at least one), never starting between a tool call and its results, and reaching
    back to the rep's latest message when the messages from there fit too. When every message
    fits, the tail is the rep's latest message and what followed it."""
    sizes = [_tokens([message]) for message in messages]
    start, kept = len(messages), 0
    while start > 0 and (start == len(messages) or kept + sizes[start - 1] <= TAIL_CEILING_TOKENS):
        start -= 1
        kept += sizes[start]
    latest_rep = max((i for i, m in enumerate(messages) if m.role == "user"), default=None)
    if start == 0 and latest_rep is not None:
        start = latest_rep
    while 0 < start < len(messages) and messages[start].role == "tool":
        start -= 1
    if (
        latest_rep is not None
        and latest_rep < start
        and sum(sizes[latest_rep:]) <= TAIL_CEILING_TOKENS
    ):
        start = latest_rep
    return start


def _tokens(messages: Iterable[Message]) -> int:
    """What messages send, at four characters a token: their text, their tool calls and what was
    written into the conversation after them."""
    chars = 0
    for message in messages:
        sent = message.content if message.api_content is None else message.api_content
        chars += len(sent) + sum(len(c.name) + len(c.arguments) for c in message.tool_calls)
        chars += sum(len(n.evidence) + len(n.trusted) + len(n.news) for n in message.notes)
    return chars // CHARS_PER_TOKEN


def _turn(message: Message) -> str:
    """A compacted message as the summarizer reads it (Hermes's labelled records)."""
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
    """`CURRENT_TASK` for the running task: how it began, unless that was the user's own first
    direction, then the user's directions. Empty when no task is running."""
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


def _summary_body(session_id: str, plan: CompressionPlan, reply: ModelReply) -> tuple[str, str]:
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
    if loaded := _loaded_skills(plan):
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


def _loaded_skills(plan: CompressionPlan) -> list[str]:
    """The skills the earlier summary named, then those a successful `Skill` among the
    compacted messages loaded: each name once, in the order first loaded."""
    names: list[str] = []
    previous = plan.previous_summary.message.content if plan.previous_summary else ""
    for line in previous.splitlines():
        if line.startswith(LOADED_SKILLS) and line.endswith(RELOAD_LOADED):
            names += line.removeprefix(LOADED_SKILLS).removesuffix(RELOAD_LOADED).split(", ")
    names += [load.name for load in skill_loads(stored.message for stored in plan.compacted)]
    return list(dict.fromkeys(names))
