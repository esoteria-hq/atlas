"""A request that changes something runs once under its request key: sent again (a second press,
a Try again after no answer came, a reconnect) it is answered as it first was and nothing runs
twice, even after a restart; request.status says whether it landed; a key a restart cut off is
never run again (docs/adr/2026-11-09-one-request-key-per-user-intent.md)."""

from collections.abc import Generator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from atlas.api import ws
from atlas.api.app import create_app
from atlas.api.contracts.routines import RoutineSaveParams
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.request_keys import (
    FORGOTTEN,
    REFUSED_BEFORE,
    REFUSED_BEFORE_FORGETTING,
    RESTARTED,
    fingerprint,
)
from atlas.store import answered_requests
from atlas.store.db import connect
from tests.api.rep_client import rep_client
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.test_ws_remove_and_forget import LISBON
from tests.api.test_ws_smartlead import KEY, smartlead, switched_on
from tests.api.test_ws_vault import vault_key
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_rest_vendor import FakeRestVendor

__all__ = ["smartlead", "switched_on", "vault_key"]

ROUTINE: Json = {
    "name": "Friday deals",
    "instruction": "Every Friday, tell me which deals slipped.",
    "description": "Tells you every Friday which deals slipped.",
    "trigger": {"kind": "schedule", "cron": "0 9 * * 5"},
}


def _fingerprint(params: Json) -> str:
    return fingerprint("routine.save", RoutineSaveParams.model_validate(params))


def _routines(rpc: Rpc) -> list[str]:
    """The user's own routines, by name: the briefs Atlas keeps as routines left out."""
    listed = rpc.call("routine.list")["routines"]
    return [routine["name"] for routine in listed if not routine["name"].endswith("brief")]


def test_a_new_routine_saved_again_under_its_key_is_saved_once(rpc: Rpc) -> None:
    first = rpc.call("routine.save", {**ROUTINE, "request_key": "k-1"})

    # No answer came in time, so the user pressed Save again: the same intent, the same key.
    again = rpc.call("routine.save", {**ROUTINE, "request_key": "k-1"})

    assert again == first
    assert _routines(rpc) == ["Friday deals"]


def test_without_a_key_a_request_runs_each_time_it_comes(rpc: Rpc) -> None:
    rpc.call("routine.save", ROUTINE)
    rpc.call("routine.save", ROUTINE)

    assert _routines(rpc) == ["Friday deals", "Friday deals"]


def test_a_refusal_is_the_first_answer_too(rpc: Rpc) -> None:
    gone: Json = {"routine_id": "no-such-routine", "request_key": "k-1"}
    with pytest.raises(RpcError) as first:
        rpc.call("routine.run", gone)
    with pytest.raises(RpcError) as again:
        rpc.call("routine.run", gone)

    assert (again.value.code, again.value.message) == (first.value.code, first.value.message)


def test_a_key_sent_with_another_request_is_refused_and_runs_nothing(rpc: Rpc) -> None:
    rpc.call("routine.save", {**ROUTINE, "request_key": "k-1"})

    with pytest.raises(RpcError) as refused:
        rpc.call("routine.save", {**ROUTINE, "name": "Monday deals", "request_key": "k-1"})

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    assert "another request" in refused.value.message
    assert _routines(rpc) == ["Friday deals"]


def test_request_status_says_whether_a_request_landed(rpc: Rpc) -> None:
    before = rpc.call("request.status", {"request_key": "k-1"})
    rpc.call("routine.save", {**ROUTINE, "request_key": "k-1"})
    after = rpc.call("request.status", {"request_key": "k-1"})
    with pytest.raises(RpcError):
        rpc.call("routine.run", {"routine_id": "no-such-routine", "request_key": "k-2"})
    refused = rpc.call("request.status", {"request_key": "k-2"})

    assert (before, after, refused) == (
        {"outcome": "not_received"},
        {"outcome": "done"},
        {"outcome": "refused"},
    )


def test_after_a_restart_a_request_sent_again_under_its_key_does_not_run_again(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    with _engine(fake_openai, clock) as rpc:
        rpc.call("routine.save", {**ROUTINE, "request_key": "k-1"})

    with _engine(fake_openai, clock) as rpc:
        landed = rpc.call("request.status", {"request_key": "k-1"})
        with pytest.raises(RpcError) as again:
            rpc.call("routine.save", {**ROUTINE, "request_key": "k-1"})
        routines = _routines(rpc)

    # The first answer isn't stored (it can hold the user's words): the repeat is told it was.
    assert landed == {"outcome": "done"}
    assert (again.value.code, again.value.message) == (RpcErrorCode.ALREADY_ANSWERED, RESTARTED)
    assert routines == ["Friday deals"]


@pytest.mark.usefixtures("vault_key")
def test_after_a_restart_a_vault_entry_sent_again_and_again_under_its_key_is_saved_once(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    # The verifier's c6: saved, the engine restarted before its answer came, then Save pressed
    # twice more. The desktop keeps the key, so each press is answered the same.
    office: Json = {"kind": "contact", "details": {"label": "Office", "name": "Sam Roe"}}
    with _engine(fake_openai, clock) as rpc:
        rpc.call("vault.save", {**office, "request_key": "k-1"})

    with _engine(fake_openai, clock) as rpc:
        codes: list[int] = []
        for _ in range(2):
            with pytest.raises(RpcError) as again:
                rpc.call("vault.save", {**office, "request_key": "k-1"})
            codes.append(again.value.code)
        labels = [entry["contact"]["label"] for entry in rpc.call("vault.list")["entries"]]

    assert codes == [RpcErrorCode.ALREADY_ANSWERED] * 2
    assert labels == ["Office"]


def test_a_request_refused_before_a_restart_is_not_answered_as_done(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    gone: Json = {"routine_id": "no-such-routine", "request_key": "k-1"}
    with _engine(fake_openai, clock) as rpc, pytest.raises(RpcError):
        rpc.call("routine.run", gone)

    with _engine(fake_openai, clock) as rpc, pytest.raises(RpcError) as again:
        rpc.call("routine.run", gone)

    # Refused, nothing changed: a refusal the desktop lets its key go for, never "already done".
    assert (again.value.code, again.value.message) == (RpcErrorCode.INVALID_PARAMS, REFUSED_BEFORE)


def test_a_request_refused_before_forget_everything_says_so_not_a_restart(rpc: Rpc) -> None:
    gone: Json = {"routine_id": "no-such-routine", "request_key": "k-1"}
    with pytest.raises(RpcError):
        rpc.call("routine.run", gone)
    rpc.call("rep.forget")

    with pytest.raises(RpcError) as again:
        rpc.call("routine.run", gone)

    assert (again.value.code, again.value.message) == (
        RpcErrorCode.INVALID_PARAMS,
        REFUSED_BEFORE_FORGETTING,
    )


def test_forget_everything_sent_again_after_its_answer_was_lost_gets_that_answer(
    rpc: Rpc,
) -> None:
    first = rpc.call("rep.forget", {"request_key": "k-1"})

    again = rpc.call("rep.forget", {"request_key": "k-1"})

    assert again == first


def test_a_request_a_restart_cut_off_is_unknown_and_never_runs_again(rpc: Rpc) -> None:
    # The engine accepted the request, then stopped before it could answer.
    with closing(connect()) as database:
        answered_requests.accept(database, "k-1", "routine.save", _fingerprint(ROUTINE), now=0)

    status = rpc.call("request.status", {"request_key": "k-1"})
    with pytest.raises(RpcError) as again:
        rpc.call("routine.save", {**ROUTINE, "request_key": "k-1"})

    assert status == {"outcome": "unknown"}
    assert again.value.code == RpcErrorCode.OUTCOME_UNKNOWN
    assert _routines(rpc) == []


def test_a_request_whose_socket_closed_still_lands_once(client: TestClient) -> None:
    with client.websocket_connect("/ws") as socket:
        Rpc(socket).send("routine.save", {**ROUTINE, "request_key": "k-1"})

    with client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        landed = rpc.call("request.status", {"request_key": "k-1"})
        again = rpc.call("routine.save", {**ROUTINE, "request_key": "k-1"})
        routines = _routines(rpc)

    assert landed == {"outcome": "done"}
    assert again["routine"]["name"] == "Friday deals"
    assert routines == ["Friday deals"]


def test_after_forget_everything_a_request_sent_again_says_why_it_wont_run(rpc: Rpc) -> None:
    rpc.call("routine.save", {**ROUTINE, "request_key": "k-1"})
    rpc.call("rep.forget")

    landed = rpc.call("request.status", {"request_key": "k-1"})
    with pytest.raises(RpcError) as again:
        rpc.call("routine.save", {**ROUTINE, "request_key": "k-1"})

    assert landed == {"outcome": "done"}
    assert (again.value.code, again.value.message) == (RpcErrorCode.ALREADY_ANSWERED, FORGOTTEN)
    assert _routines(rpc) == ["Friday deals"]


def test_a_pasted_key_and_forgotten_words_never_reach_the_store(
    rpc: Rpc, smartlead: FakeRestVendor, switched_on: None, isolated_home: Path
) -> None:
    rpc.call("memory.add_line", {"file": "business", "text": LISBON, "request_key": "k-1"})
    added = rpc.call(
        "connection.add_key",
        {"connector": "smartlead", "key": KEY, "settings": {}, "request_key": "k-2"},
    )
    rpc.call("memory.forget", {"text": LISBON, "request_key": "k-3"})

    with closing(connect()) as database:
        rows = [str(row) for row in database.execute("SELECT * FROM answered_requests")]
    databases = [path for path in isolated_home.rglob("*.db*") if KEY.encode() in path.read_bytes()]

    assert added["connection"]["state"] == "connected"
    assert len(rows) == 3
    assert [row for row in rows if KEY in row or "Lisbon" in row] == []
    assert databases == []


class _Unsendable(BaseModel):
    """A result the wire can't carry: a value with no JSON form."""

    value: object


def test_a_request_that_ran_but_whose_answer_could_not_be_sent_never_runs_again(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    save = ws.HANDLERS["routine.save"]

    async def saved_unsendably(connection: ws.RpcConnection, params: Any) -> BaseModel:
        await save(connection, params)
        return _Unsendable(value=object())

    monkeypatch.setitem(ws.HANDLERS, "routine.save", saved_unsendably)
    rpc.send("routine.save", {**ROUTINE, "request_key": "k-1"})

    # It saved, then broke: the engine can't say how it ended, so the window keeps its key and
    # pressing Save again never runs it again.
    landed = rpc.call("request.status", {"request_key": "k-1"})
    with pytest.raises(RpcError) as again:
        rpc.call("routine.save", {**ROUTINE, "request_key": "k-1"})

    assert landed == {"outcome": "unknown"}
    assert again.value.code == RpcErrorCode.OUTCOME_UNKNOWN
    assert _routines(rpc) == ["Friday deals"]


@contextmanager
def _engine(fake_openai: FakeOpenAI, clock: MovableClock) -> Generator[Rpc]:
    """One run of the engine on the test's ATLAS_HOME, with one client socket."""
    with (
        rep_client(create_app(openai=fake_openai.client(), clock=clock)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket)
