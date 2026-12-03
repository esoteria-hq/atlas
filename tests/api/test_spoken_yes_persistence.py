"""Spoken questions, accepted counts and decision receipts survive restart per profile."""

import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.google_accounts import connect_google
from tests.api.rep_client import rep_client
from tests.api.rpc import Json, Rpc
from tests.api.spoken_card_cases import seeded
from tests.api.spoken_decisions import challenge as _challenge
from tests.api.spoken_decisions import voice as _voice
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD

ACCOUNT = "rowan@example.com"


def _application(model: FakeOpenAI, google: FakeGoogle, clock: MovableClock) -> TestClient:
    return rep_client(
        create_app(
            openai=model.client(),
            providers=Providers(google.provider()),
            clock=clock,
            run_briefs=False,
            learn_your_voice=False,
            restart_within=0,
        )
    )


def _settled(rpc: Rpc, identifier: str) -> Json:
    until = time.monotonic() + HANG_GUARD
    while True:
        card = next(
            c
            for c in rpc.call("approval.list", {"include_recent": True})["cards"]
            if c["id"] == identifier
        )
        if card["status"] not in {"pending", "sending"}:
            return card
        assert time.monotonic() < until
        time.sleep(0.02)


def _confirmed(rpc: Rpc, card: Json, identity: str) -> None:
    decision = _voice(card, decision_id=identity)
    token = _challenge(rpc, decision)["confirm_id"]
    rpc.call("approval.decide", {**decision, "confirm_id": token})
    assert _settled(rpc, card["id"])["status"] == "sent"


def test_a_question_and_its_used_token_count_and_receipt_survive_engine_restarts(
    fake_openai: FakeOpenAI, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    with (
        _application(fake_openai, fake_google, clock) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        connection = connect_google(rpc, browser, fake_google, ACCOUNT)
        card = seeded(rpc, connection, "email.send")
        decision = _voice(card, decision_id="survives-restart")
        asked = _challenge(rpc, decision)
    with (
        _application(fake_openai, fake_google, clock) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        assert _challenge(rpc, decision) == asked
        confirmed = {**decision, "confirm_id": asked["confirm_id"]}
        rpc.call("approval.decide", confirmed)
        assert _settled(rpc, card["id"])["status"] == "sent"
        assert len(fake_google.sent(ACCOUNT)) == 1
        for number in range(2):
            _confirmed(rpc, seeded(rpc, connection, "email.send"), f"following-{number}")
    with (
        _application(fake_openai, fake_google, clock) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        assert rpc.call("approval.decide", confirmed)["card"]["status"] == "sent"
        recovered = rpc.call("approval.decision_status", {"decision_id": "survives-restart"})
        assert recovered["card"]["status"] == "sent"
        fourth = seeded(rpc, connection, "email.send")
        assert fourth["spoken_confirm"] is None
        invalid = _challenge(rpc, _voice(fourth, confirm_id=asked["confirm_id"]))
        assert invalid["confirm_id"] is None
        rpc.call("approval.decide", _voice(fourth))
        assert _settled(rpc, fourth["id"])["status"] == "sent"
        assert len(fake_google.sent(ACCOUNT)) == 4


def test_forget_everything_keeps_the_spoken_count_but_another_profile_starts_at_zero(
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
    isolated_home: Path,
    migrated_database: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with (
        _application(fake_openai, fake_google, clock) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        connection = connect_google(rpc, browser, fake_google, ACCOUNT)
        for number in range(3):
            _confirmed(rpc, seeded(rpc, connection, "email.send"), f"confirmed-{number}")
        rpc.call("rep.forget")  # allow-word: rep - the existing RPC method name
        assert seeded(rpc, connection, "email.send")["spoken_confirm"] is None
    other = isolated_home.parent / "other-profile"
    other.mkdir()
    monkeypatch.setenv("ATLAS_HOME", str(other))
    shutil.copyfile(migrated_database, paths.database())
    with (
        _application(fake_openai, fake_google, clock) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        connection = connect_google(rpc, browser, fake_google, ACCOUNT)
        first = seeded(rpc, connection, "email.send")
        assert first["spoken_confirm"] is not None
        assert _challenge(rpc, _voice(first))["confirm_id"]
