"""A request that changes something runs once, under the request key the desktop made.

See docs/adr/2026-11-09-one-request-key-per-user-intent.md."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import sqlite3
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, cast

from pydantic import BaseModel, SecretStr

from atlas import paths
from atlas.api.contracts.request_keys import (
    RUN_AGAIN_WHEN_UNKNOWN,
    Keyed,
    RequestStatusParams,
    RequestStatusResult,
)
from atlas.api.contracts.rpc import RpcErrorBody, RpcErrorCode, RpcFailure, RpcSuccess
from atlas.api.method_answers import rpc
from atlas.local_secrets import secret
from atlas.store import answered_requests

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

logger = logging.getLogger(__name__)

type Answer = RpcSuccess | RpcFailure

BROKE = "Atlas hit an internal error."

UNKNOWN = (
    "Atlas stopped before it could say whether this went through, so it won't do it again. "
    "Check whether it happened before asking again."
)
ANOTHER_REQUEST = "This request key already belongs to another request."
RESTARTED = (
    "Atlas already answered this before it restarted, so it won't do it again. "
    "What it did shows on the page."
)
FORGOTTEN = (
    "Atlas answered this before Forget everything, which cleared what it kept of it, so it "
    "won't do it again."
)
REFUSED_BEFORE = (
    "Atlas turned this down before it restarted, and nothing changed. Ask again to try it afresh."
)
REFUSED_BEFORE_FORGETTING = (
    "Atlas turned this down before Forget everything, and nothing changed. Ask again to try it "
    "afresh."
)

# Methods that make what their key names, the same thing each time the key comes, so a repeat needs
# nothing stored and is never answered as done.
NAMED_BY_THEIR_KEY = frozenset({"session.create"})

# How long this process keeps a first answer for a repeat: past the ten minutes a desktop holds a
# lost key. Later, or after a restart, a repeat is told it was answered (`RESTARTED`).
ANSWERS_KEPT_SECONDS = 15 * 60


@dataclass(frozen=True)
class _Going:
    method: str
    fingerprint: str
    task: asyncio.Task[Answer]


@dataclass(frozen=True)
class _Kept:
    answer: Answer
    at: float


class RequestsGoing:
    """The keyed requests this process is carrying out now, each until it has its answer; the
    first answers of those done, for a repeat; and Forget everything, which no keyed request
    is accepted during."""

    def __init__(self) -> None:
        self._going: dict[str, _Going] = {}
        self._answers: dict[str, _Kept] = {}
        self._not_forgetting = asyncio.Event()
        self._not_forgetting.set()

    def going(self, request_key: str) -> _Going | None:
        return self._going.get(request_key)

    def start(
        self, request_key: str, method: str, fingerprint: str, work: Awaitable[Answer]
    ) -> _Going:
        going = _Going(method, fingerprint, asyncio.ensure_future(work))
        self._going[request_key] = going
        going.task.add_done_callback(lambda _: self._going.pop(request_key, None))
        return going

    def answered(self, request_key: str, answer: Answer, *, now: float) -> None:
        self._answers = {
            key: kept
            for key, kept in self._answers.items()
            if kept.at >= now - ANSWERS_KEPT_SECONDS
        }
        self._answers[request_key] = _Kept(answer, now)

    def answer(self, request_key: str, *, now: float) -> Answer | None:
        """The first answer to the key, while it is kept (`ANSWERS_KEPT_SECONDS`)."""
        kept = self._answers.get(request_key)
        if kept is None or kept.at < now - ANSWERS_KEPT_SECONDS:
            return None
        return kept.answer

    async def not_forgetting(self) -> None:
        await self._not_forgetting.wait()

    @asynccontextmanager
    async def forgetting(self) -> AsyncGenerator[None]:
        """While Forget everything runs: a keyed request that comes meanwhile waits before it is
        accepted, as other new work does; the first answers kept go when it ends."""
        self._not_forgetting.clear()
        try:
            yield
        finally:
            self._answers.clear()
            self._not_forgetting.set()


def key_of(method: str, params: BaseModel) -> str | None:
    """The key `answer_once` takes the request under; None for one sent without a key, or for a
    method that makes what its key names (`NAMED_BY_THEIR_KEY`)."""
    if method in NAMED_BY_THEIR_KEY or not isinstance(params, Keyed):
        return None
    return params.request_key


def chat_named_by(request_key: str) -> str:
    """The id of the chat `session.create` makes under `request_key`: the same for the same key,
    after a restart too, and shaped as any other session id."""
    return hashlib.sha256(b"chat:" + request_key.encode()).hexdigest()[:32]


def _plain_for_hash(value: object) -> object:
    """Unwrap SecretStr recursively strictly for HMAC fingerprinting (never logged or returned)."""
    if isinstance(value, SecretStr):
        return value.get_secret_value()
    if isinstance(value, BaseModel):
        return {name: _plain_for_hash(getattr(value, name)) for name in type(value).model_fields}
    if isinstance(value, dict):
        items = cast(dict[object, object], value)
        return {str(k): _plain_for_hash(v) for k, v in items.items()}
    if isinstance(value, list | tuple):
        seq = cast(list[object] | tuple[object, ...], value)
        return [_plain_for_hash(item) for item in seq]
    return value


def fingerprint(method: str, params: BaseModel) -> str:
    """An HMAC-SHA256 of the method and its params, the key left out, under the profile's own
    secret (`paths.request_key_secret`, beside its other local secrets, never in the database):
    the same request always gives the same one, none of its words can be read back from it, and
    a guessed one (an API key) can't be checked against it without that secret."""
    dumped = params.model_dump(mode="python", exclude={"request_key"})
    request = {"method": method, "params": _plain_for_hash(dumped)}
    canonical = json.dumps(
        request, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    )
    return hmac.new(secret(paths.request_key_secret()), canonical.encode(), "sha256").hexdigest()


def _refused(request_id: int | str, code: RpcErrorCode, message: str) -> RpcFailure:
    return RpcFailure(id=request_id, error=RpcErrorBody(code=code, message=message))


class Broke(Exception):
    """A request's handler raised rather than answered or turned it down: it may have changed
    something first."""


async def _carried(
    request_id: int | str, method: str, carry_out: Callable[[], Awaitable[Answer]]
) -> tuple[Answer, bool]:
    try:
        return await carry_out(), False
    except Broke:
        logger.exception("%s failed", method)
        return _refused(request_id, RpcErrorCode.INTERNAL_ERROR, BROKE), True


def _not_finished(answer: Answer) -> bool:
    """Ended not finished (`NOT_FINISHED`): its outcome is unknown as a break's is."""
    return isinstance(answer, RpcFailure) and answer.error.code == RpcErrorCode.NOT_FINISHED


def _runs_again(accepted: answered_requests.Accepted, method: str, fingerprint: str) -> bool:
    return (
        method in RUN_AGAIN_WHEN_UNKNOWN
        and accepted.outcome is None
        and accepted.method == method
        and (accepted.forgotten or accepted.fingerprint == fingerprint)
    )


def _repeated(
    request_id: int | str,
    accepted: answered_requests.Accepted,
    method: str,
    fingerprint: str,
    first: Answer | None,
) -> Answer:
    another = accepted.method != method or (
        not accepted.forgotten and accepted.fingerprint != fingerprint
    )
    if another:
        return _refused(request_id, RpcErrorCode.INVALID_PARAMS, ANOTHER_REQUEST)
    if first is not None:
        return first.model_copy(update={"id": request_id})
    if accepted.outcome is None:
        return _refused(request_id, RpcErrorCode.OUTCOME_UNKNOWN, UNKNOWN)
    if accepted.outcome == "refused":
        why = REFUSED_BEFORE_FORGETTING if accepted.forgotten else REFUSED_BEFORE
        return _refused(request_id, RpcErrorCode.INVALID_PARAMS, why)
    if accepted.forgotten:
        return _refused(request_id, RpcErrorCode.ALREADY_ANSWERED, FORGOTTEN)
    return _refused(request_id, RpcErrorCode.ALREADY_ANSWERED, RESTARTED)


@dataclass(frozen=True)
class Keeping:
    """Where request keys are kept: the requests going and answered in this process, the store,
    and the clock."""

    requests: RequestsGoing
    database: sqlite3.Connection
    clock: Callable[[], datetime]


def keeping(connection: RpcConnection) -> Keeping:
    return Keeping(
        connection.sessions.requests_going, connection.database, connection.accounts.clock
    )


async def answer_once(
    keeping: Keeping,
    request_id: int | str,
    method: str,
    params: BaseModel,
    request_key: str | None,
    carry_out: Callable[[], Awaitable[Answer]],
) -> Answer:
    """`carry_out` the request once under `request_key`, by the ADR's rule
    (docs/adr/2026-11-09-one-request-key-per-user-intent.md); one sent without a key (None) runs
    as it comes. `carry_out` answers, or raises `Broke` when its handler broke
    (`INTERNAL_ERROR`)."""
    if request_key is None:
        answer, _ = await _carried(request_id, method, carry_out)
        return answer
    requests, database, clock = keeping.requests, keeping.database, keeping.clock
    sent = fingerprint(method, params)
    if (going := requests.going(request_key)) is not None:
        if (going.method, going.fingerprint) != (method, sent):
            return _refused(request_id, RpcErrorCode.INVALID_PARAMS, ANOTHER_REQUEST)
        first = await asyncio.shield(going.task)
        return first.model_copy(update={"id": request_id})
    accepted = answered_requests.find(database, request_key)
    if accepted is not None and not _runs_again(accepted, method, sent):
        first = requests.answer(request_key, now=clock().timestamp())
        return _repeated(request_id, accepted, method, sent, first)
    again = accepted is not None

    async def carried_out() -> Answer:
        await requests.not_forgetting()
        if again:
            answered_requests.accept_again(database, request_key, sent, now=clock().timestamp())
        else:
            answered_requests.accept(database, request_key, method, sent, now=clock().timestamp())
        answer, broke = await _carried(request_id, method, carry_out)
        broke = broke or _not_finished(answer)
        if isinstance(answer, RpcSuccess):
            answered_requests.answer(database, request_key, "done")
        elif again and not broke:
            answer = _refused(request_id, RpcErrorCode.OUTCOME_UNKNOWN, UNKNOWN)
        elif not (broke and method in RUN_AGAIN_WHEN_UNKNOWN):
            answered_requests.answer(database, request_key, "refused")
        requests.answered(request_key, answer, now=clock().timestamp())
        return answer

    going = requests.start(request_key, method, sent, carried_out())
    return await asyncio.shield(going.task)


async def status(connection: RpcConnection, params: RequestStatusParams) -> RequestStatusResult:
    """request.status: whether the request landed, once it has its answer or never will."""
    if (going := connection.sessions.requests_going.going(params.request_key)) is not None:
        await asyncio.shield(going.task)
    accepted = answered_requests.find(connection.database, params.request_key)
    if accepted is None:
        return RequestStatusResult(outcome="not_received")
    return RequestStatusResult(outcome=accepted.outcome or "unknown")


REQUEST_KEY_ANSWERS = (
    rpc(
        "request.status",
        status,
        (
            "After a dropped connection: did the request sent under this request key land?"
            " Answered once it has its answer or never will (one still running is waited for):"
            " done, it ran and answered with a result; refused, it was answered with a refusal;"
            " unknown, accepted but cut off by a restart, so it may have happened and is never"
            " run again; or not_received, and nothing of it will run."
        ),
    ),
)
