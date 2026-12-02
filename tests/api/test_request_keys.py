"""How the engine keeps request keys (atlas/api/request_keys.py): what the store holds of a keyed
request (never its words), a key still going or cut off sent with another request, and a key sent
while Forget everything runs (docs/adr/2026-11-09-one-request-key-per-user-intent.md)."""

import asyncio
import hashlib
import json
import sqlite3
from collections.abc import Generator
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import Field, SecretStr

from atlas import paths
from atlas.api.contracts.events import JsonValue
from atlas.api.contracts.registry import METHODS
from atlas.api.contracts.request_keys import Keyed
from atlas.api.contracts.rpc import RpcErrorBody, RpcErrorCode, RpcFailure, RpcSuccess
from atlas.api.contracts.tasks import TaskAnswerParams
from atlas.api.request_keys import (
    ANOTHER_REQUEST,
    ANSWERS_KEPT_SECONDS,
    Answer,
    Broke,
    Keeping,
    RequestsGoing,
    answer_once,
    fingerprint,
)
from atlas.store import answered_requests
from atlas.store.db import connect

# Words the user pasted or had Atlas forget, in every field of a request and in its answer.
WORDS = "sk-live-pasted-9f8e7d6c5b4a"


class LegacyTaskAnswer(Keyed):
    """The released task.answer request shape, before input provenance was recorded."""

    task_id: str
    question_id: str | None = None
    text: str
    file_ids: list[str] = Field(default_factory=list)
    answers: list[str] = Field(default_factory=list)


@pytest.mark.anyio
async def test_an_older_question_answer_receipt_recovers_without_rewriting_its_origin(
    keeping: Keeping,
) -> None:
    old = LegacyTaskAnswer(request_key="old-answer", task_id="task", text="send it")
    ran: list[str] = []

    async def first() -> Answer:
        ran.append("pressed")
        return _done({"accepted": True})

    async def never() -> Answer:
        raise AssertionError("a recovered answer must not run or record new authority")

    await answer_once(keeping, 1, "task.answer", old, "old-answer", first)
    current = TaskAnswerParams.model_validate(old.model_dump())
    recovered = await answer_once(keeping, 2, "task.answer", current, "old-answer", never)
    assert isinstance(recovered, RpcSuccess)
    spoken = current.model_copy(update={"by": "spoken"})
    changed = await answer_once(keeping, 3, "task.answer", spoken, "old-answer", never)
    assert isinstance(changed, RpcFailure)
    assert changed.error.code == RpcErrorCode.INVALID_PARAMS
    assert ran == ["pressed"]


@pytest.fixture
def database() -> Generator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


@pytest.fixture
def keeping(database: sqlite3.Connection) -> Keeping:
    return Keeping(RequestsGoing(), database, lambda: datetime(2026, 11, 9, tzinfo=UTC))


def _done(result: dict[str, JsonValue] | None = None) -> Answer:
    return RpcSuccess(id=0, result=result or {})


def _rows(database: sqlite3.Connection) -> list[tuple[object, ...]]:
    return database.execute("SELECT * FROM answered_requests").fetchall()


@pytest.mark.anyio
@pytest.mark.filterwarnings("ignore::UserWarning")
async def test_no_keyed_request_leaves_its_words_or_its_answer_in_the_store(
    keeping: Keeping, database: sqlite3.Connection
) -> None:
    keyed = {name: c.params for name, c in METHODS.items() if issubclass(c.params, Keyed)}

    for number, (method, params) in enumerate(sorted(keyed.items())):
        # Every field holds the words, whatever its type: the store must keep none of them.
        fields: dict[str, Any] = {
            name: SecretStr(WORDS) if "SecretStr" in str(field.annotation) else WORDS
            for name, field in params.model_fields.items()
        }
        sent = params.model_construct(None, **fields)

        async def carry_out(number: int = number) -> Answer:
            if number % 2:
                return _done({"echo": WORDS})
            return RpcFailure(id=0, error=RpcErrorBody(code=-32602, message=WORDS))

        await answer_once(keeping, number, method, sent, f"k-{number}", carry_out)

    held = [row[1] for row in _rows(database) if WORDS in str(row)]
    assert len(_rows(database)) == len(keyed) > 100
    assert held == [], f"The store kept a request's words or its answer for: {held}"


@pytest.mark.anyio
async def test_a_key_still_going_sent_with_another_request_is_refused(keeping: Keeping) -> None:
    let_go = asyncio.Event()
    ran: list[str] = []

    async def slow() -> Answer:
        ran.append("first")
        await let_go.wait()
        return _done()

    async def other() -> Answer:
        ran.append("other")
        return _done()

    params = Keyed(request_key="k-1")
    first = asyncio.ensure_future(answer_once(keeping, 1, "routine.save", params, "k-1", slow))
    await asyncio.sleep(0)
    refused = await answer_once(keeping, 2, "routine.delete", params, "k-1", other)
    let_go.set()
    await first

    assert isinstance(refused, RpcFailure)
    assert (refused.error.code, refused.error.message) == (
        RpcErrorCode.INVALID_PARAMS,
        ANOTHER_REQUEST,
    )
    assert ran == ["first"]


@pytest.mark.anyio
async def test_a_key_a_restart_cut_off_sent_with_another_request_is_another_request(
    keeping: Keeping, database: sqlite3.Connection
) -> None:
    params = Keyed(request_key="k-1")
    answered_requests.accept(
        database, "k-1", "routine.save", fingerprint("routine.save", params), now=0
    )

    async def never() -> Answer:
        raise AssertionError("a key accepted before never runs again")

    cut_off = await answer_once(keeping, 1, "routine.save", params, "k-1", never)
    other = await answer_once(keeping, 2, "routine.delete", params, "k-1", never)

    assert isinstance(cut_off, RpcFailure) and isinstance(other, RpcFailure)
    assert cut_off.error.code == RpcErrorCode.OUTCOME_UNKNOWN
    assert (other.error.code, other.error.message) == (RpcErrorCode.INVALID_PARAMS, ANOTHER_REQUEST)


@pytest.mark.anyio
async def test_a_key_sent_while_forget_everything_runs_waits_to_be_accepted(
    keeping: Keeping, database: sqlite3.Connection
) -> None:
    ran: list[str] = []

    async def save() -> Answer:
        ran.append("saved")
        return _done()

    async with keeping.requests.forgetting():
        sent = asyncio.ensure_future(
            answer_once(keeping, 1, "routine.save", Keyed(request_key="k-1"), "k-1", save)
        )
        for _ in range(5):
            await asyncio.sleep(0)
        during = (ran.copy(), _rows(database))

    await sent

    assert during == ([], [])
    assert ran == ["saved"]
    assert answered_requests.find(database, "k-1") == answered_requests.Accepted(
        "routine.save", fingerprint("routine.save", Keyed()), "done"
    )


@pytest.mark.anyio
async def test_the_stored_fingerprint_is_not_the_plain_sha256_of_the_request(
    keeping: Keeping, database: sqlite3.Connection
) -> None:
    # A pasted API key guessed and hashed must not match its row: the fingerprint is keyed by the
    # profile's own secret, kept beside its other local secrets, never in the database.
    params = Keyed(request_key="k-1")
    request: dict[str, object] = {"method": "connection.add_key", "params": {}}
    canonical = json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    await answer_once(keeping, 1, "connection.add_key", params, "k-1", _answered)
    stored = answered_requests.find(database, "k-1")

    assert stored is not None
    assert stored.fingerprint == fingerprint("connection.add_key", params)
    assert stored.fingerprint != hashlib.sha256(canonical.encode()).hexdigest()
    assert paths.request_key_secret().stat().st_mode & 0o777 == 0o600


async def _answered() -> Answer:
    return _done()


def test_a_first_answer_is_kept_fifteen_minutes_however_quiet_the_engine() -> None:
    requests = RequestsGoing()
    requests.answered("k-1", _done({"saved": "yes"}), now=0)

    assert requests.answer("k-1", now=ANSWERS_KEPT_SECONDS) == _done({"saved": "yes"})
    assert requests.answer("k-1", now=ANSWERS_KEPT_SECONDS + 1) is None


async def _broke() -> Answer:
    raise Broke from sqlite3.OperationalError("database is locked")


async def _never() -> Answer:
    raise AssertionError("a key answered before never runs again")


@pytest.mark.anyio
async def test_a_request_that_broke_is_turned_down_as_one_that_changed_nothing(
    keeping: Keeping, database: sqlite3.Connection
) -> None:
    # Every method but Forget everything: the desktop lets its key go, so it is stored as it says.
    params = Keyed(request_key="k-1")
    failed = await answer_once(keeping, 1, "routine.save", params, "k-1", _broke)
    restarted = Keeping(RequestsGoing(), database, keeping.clock)
    again = await answer_once(restarted, 2, "routine.save", params, "k-1", _never)

    assert isinstance(failed, RpcFailure) and isinstance(again, RpcFailure)
    assert failed.error.code == RpcErrorCode.INTERNAL_ERROR
    assert again.error.code == RpcErrorCode.INVALID_PARAMS
    stored = answered_requests.find(database, "k-1")
    assert stored is not None and stored.outcome == "refused"


@pytest.mark.anyio
async def test_forget_everything_that_broke_runs_again_under_its_key_with_no_restart(
    keeping: Keeping, database: sqlite3.Connection
) -> None:
    params = Keyed(request_key="forget-1")

    async def forget() -> Answer:
        return _done({"sessions": 1})

    failed = await answer_once(keeping, 1, "rep.forget", params, "forget-1", _broke)
    unknown = answered_requests.find(database, "forget-1")
    again = await answer_once(keeping, 2, "rep.forget", params, "forget-1", forget)

    assert isinstance(failed, RpcFailure) and failed.error.code == RpcErrorCode.INTERNAL_ERROR
    assert unknown is not None and unknown.outcome is None
    assert isinstance(again, RpcSuccess) and again.result == {"sessions": 1}
    stored = answered_requests.find(database, "forget-1")
    assert stored is not None and stored.outcome == "done"


@pytest.mark.anyio
async def test_forget_everything_a_restart_cut_off_runs_again_under_its_key(
    keeping: Keeping, database: sqlite3.Connection
) -> None:
    # Running it again ends the same, so its unknown outcome is no reason to refuse it: the user
    # who presses again after a restart gets it done rather than ten minutes of "may have".
    params = Keyed(request_key="forget-1")
    answered_requests.accept(
        database, "forget-1", "rep.forget", fingerprint("rep.forget", params), now=0
    )
    ran: list[str] = []

    async def forget() -> Answer:
        ran.append("forgot")
        return _done({"sessions": 0})

    again = await answer_once(keeping, 1, "rep.forget", params, "forget-1", forget)

    assert ran == ["forgot"]
    assert isinstance(again, RpcSuccess) and again.result == {"sessions": 0}
    stored = answered_requests.find(database, "forget-1")
    assert stored is not None and stored.outcome == "done"
