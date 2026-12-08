"""Red-first tests for Round-2 Engine P0 fixes (P0.6, P0.7, P0.8, P0.9, P0.10, P0.12)."""

import asyncio
import os
import sqlite3
from collections.abc import AsyncIterator, Iterator
from contextlib import closing
from pathlib import Path
from typing import Any, cast

import pytest
from openai import AsyncOpenAI
from pydantic import SecretStr

from atlas import config, key_file, speech_models
from atlas.api import app as api_app
from atlas.approvals import cost_cards
from atlas.connections import apollo_emails
from atlas.connections.reach import Reach
from atlas.harness.gemini_transport import GeminiTransport
from atlas.harness.openai_transport import ModelRequest, NoModel, OpenAITransport, TextDelta
from atlas.integrations import speech_keys, tokens
from atlas.integrations.deepgram import Deepgram, Transcript, Turn
from atlas.integrations.errors import ProviderError
from atlas.integrations.providers import OAuthApp, Provider, Providers
from atlas.local_models import LocalModels, ModelState
from atlas.store import approvals, failed_cards, model_keys, prospects, sessions
from atlas.store.approvals import Card
from atlas.store.db import connect
from atlas.text_security import redact
from atlas.voice.meeting_stt import DeepgramMeetings, MeetingTranscript

NOW = 1_794_000_000.0
REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def test_p0_6_own_key_plan_never_falls_back_to_atlas_key_on_coding_relay(
    database: sqlite3.Connection,
) -> None:
    model_keys.remember_plan(database, "own-key")
    model_keys.save(
        database,
        "anthropic",
        "claude-sonnet-4-6",
        SecretStr("sk-ant-api03-user-key-1234567890"),
        now=NOW,
    )
    atlas_client = AsyncOpenAI(api_key="sk-atlas-server-key-9999999999")
    transport = OpenAITransport(
        atlas_client,
        model=config.language_model().model,
        profile="test",
        database=database,
    )

    relayed = transport.relayed()
    assert isinstance(relayed, str), f"Expected refusal string, got {relayed!r}"
    assert isinstance(transport.coding_wire(messages=False), NoModel)
    assert transport.coding_wire(messages=True) == "messages"


def test_p0_7_apollo_partial_spend_settles_unknown_not_retryable_failed(
    database: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        prospects.Prospect(name=f"Person {i}", title="VP", company="Acme", website="acme.test")
        for i in range(15)
    ]
    list_id = prospects.make_list(
        database,
        name="Leads",
        ask="find leads",
        source="apollo",
        search={},
        people=rows,
        session_id=None,
        now=NOW,
    ).list.id
    card = Card(
        id="card-apollo-1",
        session_id="chat-1",
        tool_call_id="call-1",
        connection_id="conn-apollo",
        account="apollo@acme.test",
        kind="credits.spend",
        payload={"work": "apollo.emails", "list_id": list_id, "count": 15},
        proposed_payload={"work": "apollo.emails", "list_id": list_id, "count": 15},
        summary="15 credits",
        status="sending",
        problem=None,
        result_id=None,
        result_link=None,
        outcome=None,
        created_at=NOW,
        decided_at=NOW,
    )

    calls = 0

    async def fake_match_emails(
        _reach: Reach, batch: list[prospects.Prospect]
    ) -> apollo_emails.Matched:
        nonlocal calls
        calls += 1
        if calls == 1:
            return apollo_emails.Matched(
                found=[
                    apollo_emails.FoundEmail(
                        email=f"{person.name.lower().replace(' ', '.')}@acme.test",
                        status="verified",
                        person=person,
                    )
                    for person in batch
                ],
                credits=float(len(batch)),
            )
        raise ProviderError("failed", "Apollo refused this batch (422).", status=422)

    async def fake_credits_left(_reach: Reach) -> float:
        return 100.0 - (10.0 * calls)

    monkeypatch.setattr(apollo_emails, "match_emails", fake_match_emails)
    monkeypatch.setattr(apollo_emails, "credits_left", fake_credits_left)

    spent = asyncio.run(cost_cards.execute(card, cast(Reach, object()), database))
    assert calls == 2
    assert spent.status == "failed"
    assert float(spent.outcome.get("credits_spent") or 0) > 0
    sessions.create_session(database, "chat-1", source="chat", model="m", now=NOW)
    stored = approvals.create_card(
        database,
        session_id="chat-1",
        tool_call_id="call-1",
        connection_id="conn-apollo",
        account="apollo@acme.test",
        kind="credits.spend",
        payload=card.payload,
        summary="15 credits",
        now=NOW,
    )
    approvals.start_sending(database, stored.id, card.payload, now=NOW)
    approvals.finish(database, stored.id, "failed", problem=spent.problem, outcome=spent.outcome)
    assert stored.id not in failed_cards.stuck(database, [stored.id]), (
        "Partial spend must not be shown as retryable"
    )


def test_p0_8_key_file_works_without_os_fchmod(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(os, "fchmod", raising=False)
    key_file.replace(
        {"GOOGLE_DESKTOP_CLIENT_ID_OFFERED"},
        {"GOOGLE_DESKTOP_CLIENT_ID_OFFERED": "cid-1"},
    )
    assert key_file.values({"GOOGLE_DESKTOP_CLIENT_ID_OFFERED"}) == {
        "GOOGLE_DESKTOP_CLIENT_ID_OFFERED": "cid-1"
    }


def test_p0_8_windows_installer_writes_esoteria_desktop_app_ids() -> None:
    profile_ps1 = (REPO_ROOT / "scripts" / "install-windows" / "profile.ps1").read_text()
    main_ps1 = (REPO_ROOT / "scripts" / "install-windows" / "main.ps1").read_text()
    for name in (
        "GOOGLE_DESKTOP_CLIENT_ID",
        "GOOGLE_DESKTOP_CLIENT_SECRET",
        "MS_DESKTOP_CLIENT_ID",
        "SLACK_DESKTOP_CLIENT_ID",
        "LINEAR_DESKTOP_CLIENT_ID",
        "ATLAS_GITHUB_DESKTOP_CLIENT_ID",
    ):
        assert name in profile_ps1, f"{name} missing from scripts/install-windows/profile.ps1"
    assert "Set-EsoteriaApps" in profile_ps1
    assert "Set-EsoteriaApps" in main_ps1


def test_p0_9_meetings_and_files_hot_swap_deepgram_key_and_support_windows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)

    class _UnsupportedLocal(LocalModels):
        def state(self, model: speech_models.LocalModel) -> ModelState:
            return "unsupported"

    # Build transcribers BEFORE saving a Deepgram key (simulating running engine).
    meetings_tx = api_app._meetings(_UnsupportedLocal())  # pyright: ignore[reportPrivateUsage] - tests hot-swap helper
    files_tx = api_app._files(_UnsupportedLocal())  # pyright: ignore[reportPrivateUsage] - tests hot-swap helper
    assert files_tx is not None

    deepgram_meeting_calls: list[str] = []
    deepgram_file_calls: list[str] = []

    async def fake_meeting_transcribe(
        self: DeepgramMeetings,
        audio: Path,
        speakers: list[dict[str, Any]],
        asides: list[dict[str, Any]],
        *,
        keyterms: tuple[str, ...] = (),
    ) -> MeetingTranscript:
        del self, audio, speakers, asides, keyterms
        key = speech_keys.deepgram_key()
        assert key is not None
        deepgram_meeting_calls.append(key)
        return MeetingTranscript(turns=[])

    async def fake_file_transcribe(
        self: Deepgram,
        audio: Any,
        media_type: str,
        *,
        about: str | None = None,
    ) -> Transcript:
        del audio, media_type, about
        deepgram_file_calls.append(self._key)  # pyright: ignore[reportPrivateUsage] - verifies hot-swapped key
        return Transcript(turns=(Turn(0.0, "Speaker 1", "hello"),), seconds=1.0)

    monkeypatch.setattr(DeepgramMeetings, "transcribe", fake_meeting_transcribe)
    monkeypatch.setattr(Deepgram, "transcribe", fake_file_transcribe)

    # Save Deepgram key at runtime without rebuilding app or transcribers.
    speech_keys.save_deepgram_key("dg-live-hotswap-key-12345")
    sample = tmp_path / "meeting.m4a"
    sample.write_bytes(b"fake")

    async def chunks() -> AsyncIterator[bytes]:
        yield b"fake"

    async def run() -> None:
        await meetings_tx.transcribe(sample, [], [])
        await files_tx.transcribe(chunks(), "audio/mp4")

    asyncio.run(run())

    assert deepgram_meeting_calls == ["dg-live-hotswap-key-12345"]
    assert deepgram_file_calls == ["dg-live-hotswap-key-12345"]

    # Also verify Windows with env DEEPGRAM_API_KEY alone (no sealed file) uses Deepgram.
    speech_keys.remove_deepgram_key()
    monkeypatch.setenv("DEEPGRAM_API_KEY", "dg-windows-env-key-67890")
    asyncio.run(meetings_tx.transcribe(sample, [], []))
    assert deepgram_meeting_calls[-1] == "dg-windows-env-key-67890"


@pytest.mark.parametrize("provider_name", ["linear", "notion", "pipedrive", "github"])
def test_p0_10_sign_out_pasted_key_dual_mode_providers_does_not_crash(
    provider_name: str,
) -> None:
    connection_id = f"conn-{provider_name}-key"
    tokens.save_key(connection_id, f"{provider_name}-secret-api-key-123456")
    providers = Providers()
    app_info = OAuthApp(
        provider=provider_name,
        name=provider_name,
        client_id="cid",
        client_secret="csec",
        authorize_url="https://example.test/auth",
        token_url="https://example.test/token",
        scopes=(),
    )
    provider = Provider(app=app_info, http=providers.public_http)

    # Must not raise KeyError('access_token').
    asyncio.run(providers.sign_out(provider, connection_id, now=NOW, in_logs=provider_name))


def test_p0_12_gemini_transport_remembers_key_and_is_not_hijacked(
    database: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret_key = "gm-custom-video-secret-token-0987654321"
    # Save a non-Gemini own key and also simulate Claude subscription active.
    model_keys.save(
        database,
        "anthropic",
        "claude-sonnet-4-6",
        SecretStr("sk-ant-api03-user-key-1234567890"),
        now=NOW,
    )
    model_keys.choose_subscription(database, "claude", sign_in="program", now=NOW)

    gemini = GeminiTransport(
        secret_key,
        model="gemini-3.1-pro",
        profile="test",
        database=database,
    )

    # Key must be registered for log/trace redaction.
    assert secret_key not in redact(f"leaked {secret_key} in trace")

    # Stream must go directly to GeminiTransport._stream, never hijacked by subscription/own key.
    hit_gemini = False

    async def fake_gemini_stream(
        self: GeminiTransport, request: ModelRequest, heard: Any
    ) -> AsyncIterator[TextDelta]:
        nonlocal hit_gemini
        del self, request, heard
        hit_gemini = True
        yield TextDelta("watched video")

    monkeypatch.setattr(GeminiTransport, "_stream", fake_gemini_stream)
    request = ModelRequest(
        instructions="Watch video",
        history=[],
        effort="low",
        answer_tokens=512,
        cache_scope="video",
        runs_own=True,
    )

    async def run() -> list[Any]:
        return [part async for part in gemini.stream(request)]

    parts = asyncio.run(run())
    assert hit_gemini
    assert parts == [TextDelta("watched video")]
    # usable_tokens must use Gemini's budget, not Anthropic's.
    assert gemini._own is None  # pyright: ignore[reportPrivateUsage] - verifies OwnModel disabled
