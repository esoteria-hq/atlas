"""A voice memo: a SendToUser of words alone with voice_memo, shown as a memo the
user plays; its speech is made by Deepgram's Aura-2 the first time a stretch is played, costed then
and kept, and no audio file follows it in the same turn
(docs/adr/2026-11-04-atlas-speaks-voice-memos-with-deepgram-aura-2.md)."""

import asyncio
import base64
import io
import json
import logging
import random
from contextlib import closing
from datetime import UTC, datetime
from itertools import pairwise
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas import config, local_tts, log_lines, paths, trace_view
from atlas.api import voice_memos
from atlas.api.contracts.voice_memos import VoiceMemoAudioParams
from atlas.api.rpc_errors import RpcError as ApiRpcError
from atlas.api.voice_memos import segments, stretches
from atlas.integrations import deepgram_speak, tts_server
from atlas.integrations.providers import Providers
from atlas.local_tts import LocalTtsDownloads
from atlas.proactive import run_metrics, trace_copy
from atlas.proactive.worker import Worker
from atlas.store import traces, voice_memo_audio
from atlas.store.db import connect
from atlas.tts_models import DEFAULT_LOCAL, DeepgramTtsChoice, LocalTtsChoice, ServerTtsChoice
from tests.api.fake_mac import mac_on_the_line
from tests.api.fake_mac_files import MacFolders
from tests.api.rpc import Json, Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_langfuse import ADDRESS, PUBLIC_KEY, SECRET_KEY, FakeLangfuse
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, Usage, conversation

_NO_TOKENS = Usage(input_tokens=0, output_tokens=0)
MEMO = "Your day starts with the Acme call at nine, then lunch with Jo, then the board deck."


def memo(content: str = MEMO, **more: Any) -> ToolCall:
    return ToolCall(
        "SendToUser", {"content": content, "voice_memo": True, "end_turn": True, **more}, "memo"
    )


def sent(events: list[Json]) -> list[Json]:
    return [event["payload"] for event in events if event["type"] == "message.sent"]


@pytest.fixture
def speaker(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    asked: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        spoken = json.loads(request.content)["text"]
        return httpx.Response(200, content=f"mp3:{spoken}".encode())

    monkeypatch.setenv("DEEPGRAM_API_KEY", "dg-key")
    monkeypatch.setattr(
        deepgram_speak,
        "http_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(answer)),
    )
    return asked


def test_a_memo_is_sent_as_one_message_marked_as_a_memo_and_reopens_as_one(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(memo())
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Send me a voice note summarising my day")

    [message] = sent(events)
    assert (message["content"], message["voice_memo"]) == (MEMO, True)
    [_, reply] = rpc.call("session.history", {"session_id": session})["messages"]
    [part] = reply["parts"]
    assert (part["content"], part["voice_memo"]) == (MEMO, True)


def test_playing_a_memo_speaks_each_stretch_once_and_costs_it_once(
    fake_openai: FakeOpenAI, rpc: Rpc, speaker: list[httpx.Request]
) -> None:
    fake_openai.reply(memo())
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Send me a voice note summarising my day")
    named = {"session_id": session, "tool_call_id": "memo"}

    stretches = rpc.call("voice_memo.segments", named)
    first = rpc.call("voice_memo.audio", {**named, "segment": 0})
    again = rpc.call("voice_memo.audio", {**named, "segment": 0})

    assert stretches == {"segments": [MEMO], "truncated": False}
    assert first == again
    assert first["media_type"] == "audio/mpeg"
    assert base64.b64decode(first["data"]) == f"mp3:{MEMO}".encode()
    [request] = speaker
    assert request.url.params["model"] == "aura-2-thalia-en"
    assert request.url.params["mip_opt_out"] == "true"
    assert request.headers["authorization"] == "Token dg-key"
    with closing(connect()) as database:
        [(cost,)] = database.execute(
            "SELECT actual_usd FROM call_allowances WHERE task_id IS NULL"
        ).fetchall()
    assert cost == pytest.approx(len(MEMO) * 0.030 / 1000)


def test_a_memos_speech_shows_as_its_own_call_and_counts_in_the_spend_alarm(
    fake_openai: FakeOpenAI, rpc: Rpc, speaker: list[httpx.Request]
) -> None:
    long_memo = " ".join(["Acme"] * 200)
    fake_openai.reply(memo(long_memo), usage=_NO_TOKENS)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Send me a voice note summarising my day")
    named = {"session_id": session, "tool_call_id": "memo"}

    rpc.call("voice_memo.audio", {**named, "segment": 1})

    with closing(connect()) as database:
        [speech] = traces.side_calls(database)
        spent = run_metrics.said(database, "dana", since=0, until=4e9)
    listed = trace_view.side_line(speech)
    assert "side call speech  answered  $0.0216" in listed
    assert "atlas.spend_cents:2|c|#profile:dana" in spent


def test_a_memos_words_go_with_its_chat_its_speech_recorded_only_by_length(
    fake_openai: FakeOpenAI, rpc: Rpc, speaker: list[httpx.Request], monkeypatch: pytest.MonkeyPatch
) -> None:
    paths.config_file().write_text(f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    fake_langfuse = FakeLangfuse()
    fake_openai.reply(memo(), usage=_NO_TOKENS)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Send me a voice note summarising my day")
    rpc.call("voice_memo.audio", {"session_id": session, "tool_call_id": "memo", "segment": 0})

    rpc.call("session.delete", {"session_id": session})
    copy = trace_copy.copier(http=fake_langfuse.client)
    with closing(connect()) as database:
        clock = MovableClock(datetime(2026, 10, 10, 9, 0, tzinfo=UTC))
        asyncio.run(Worker(database, Providers(), clock, kinds={}, after_look=[copy]).look())
        [speech] = traces.side_calls(database)
        sent = traces.sent(database, speech.id)
        stored = database.execute(
            "SELECT request || output FROM trace_calls UNION ALL SELECT text FROM trace_texts"
        ).fetchall()

    assert sent["input"] == [
        {"role": "user", "content": f"{len(MEMO)} characters as aura-2-thalia-en"}
    ]
    assert "board deck" not in "\n".join(row[0] for row in stored)
    assert fake_langfuse.exports
    assert "board deck" not in json.dumps(fake_langfuse.exports)


def test_speech_deepgram_refuses_leaves_a_warning_with_its_status_and_reason(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401, json={"err_code": "INVALID_AUTH", "err_msg": "Invalid credentials."}
        )

    monkeypatch.setenv("DEEPGRAM_API_KEY", "dg-key")
    monkeypatch.setattr(
        deepgram_speak,
        "http_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(refuse)),
    )
    fake_openai.reply(memo())
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Send me a voice note summarising my day")
    written = io.StringIO()
    handler = log_lines.configure(written, profile="dana")
    try:
        with pytest.raises(RpcError):
            rpc.call(
                "voice_memo.audio", {"session_id": session, "tool_call_id": "memo"} | {"segment": 0}
            )
    finally:
        logging.getLogger().removeHandler(handler)

    [line] = [
        json.loads(each) for each in written.getvalue().splitlines() if "Deepgram speech" in each
    ]
    assert line["level"] == "WARNING"
    assert "401" in line["message"]
    assert "Invalid credentials." in line["message"]
    with closing(connect()) as database:
        [speech] = traces.side_calls(database)
    assert (speech.status, speech.error_status, speech.usage.cost_usd) == ("failed", 401, 0)


def test_only_a_memo_atlas_sent_is_played(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(ToolCall("SendToUser", {"content": "Hi.", "end_turn": True}, "plain"))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Hi")

    with pytest.raises(RpcError) as refused:
        rpc.call("voice_memo.segments", {"session_id": session, "tool_call_id": "plain"})

    assert "No voice memo" in refused.value.message


def test_a_memo_with_pictures_is_refused_and_nothing_is_sent(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(memo(images=[{"url": "~/Pictures/day.png"}]))
    fake_openai.reply("")
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Send me a voice note summarising my day")

    assert sent(events) == []
    [result] = [item for item in conversation(fake_openai.requests[1]) if "output" in item]
    assert "voice_memo is only for type:text without images" in result["output"]


def test_no_audio_file_follows_a_memo_in_its_turn_but_one_may_in_the_next(
    client: TestClient, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    audio = ToolCall("SendToUser", {"type": "attachment", "url": "~/Music/day.mp3"})
    fake_openai.reply(memo(end_turn=False))
    fake_openai.reply(audio)
    fake_openai.reply("")
    session = rpc.call("session.create")["session_id"]
    folders = MacFolders()
    folders.add("~/Music/day.mp3", b"ID3 day", changed=1_791_460_800.0)

    first = rpc.submit(session, "Send me a voice note summarising my day")
    fake_openai.reply(audio)
    fake_openai.reply("")
    with mac_on_the_line(client, "mac_files") as mac, mac.serving(folders):
        second = rpc.submit(session, "Now send me the recording file from my Mac")

    assert [message["voice_memo"] for message in sent(first)] == [True]
    [result] = [item for item in conversation(fake_openai.requests[2]) if "output" in item][-1:]
    assert "A voice memo already carries this answer" in result["output"]
    assert [message["attachment"] for message in sent(second)] == [
        {"path": "~/Music/day.mp3", "alt": ""}
    ]


def test_a_memo_is_spoken_in_stretches() -> None:
    sentence = "This is one short sentence of the memo. "
    long = sentence * 200

    cut, truncated = segments(long)

    assert len(cut) == 5 and truncated
    assert len(cut[0]) <= 280 and len(cut[0]) > 280 - len(sentence)
    assert all(len(stretch) <= 1_500 for stretch in cut[1:])
    assert all(len(stretch) > 1_500 - len(sentence) for stretch in cut[1:])
    assert " ".join(cut) == " ".join(long.split())[: len(" ".join(cut))]
    assert segments("Short and sweet.") == (["Short and sweet."], False)


LOCAL = LocalTtsChoice(DEFAULT_LOCAL, "af_heart")


def _squeezed(text: str) -> str:
    return "".join(text.split())


def test_the_local_voice_speaks_the_same_words_in_finer_stretches_cut_at_sentences() -> None:
    long = "This is one short sentence of the memo. " * 200
    whole, truncated = segments(long)

    cut, also_truncated = stretches(long, LOCAL, LocalTtsDownloads())

    assert truncated and also_truncated
    assert " ".join(cut) == " ".join(whole)
    assert all(stretch.endswith(".") for stretch in cut[:-1])
    assert len(cut[0]) <= 120 and max(map(len, cut)) <= 450
    assert all(len(after) <= 2 * len(before) for before, after in pairwise(cut))


def test_a_reply_begun_on_the_earlier_weights_keeps_its_stretches_until_a_restart() -> None:
    earlier = DEFAULT_LOCAL.earlier_weights
    assert earlier is not None
    folder = paths.atlas_home() / "models" / "tts" / DEFAULT_LOCAL.id
    folder.mkdir(parents=True)
    for pinned in (earlier, DEFAULT_LOCAL.voices_file, *DEFAULT_LOCAL.lexicons):
        with (folder / pinned.name).open("wb") as sparse:
            sparse.truncate(pinned.size)
    long = "This is one short sentence of the memo. " * 40
    downloads = LocalTtsDownloads()

    assert stretches(long, LOCAL, downloads) == segments(long)
    with (folder / DEFAULT_LOCAL.weights.name).open("wb") as sparse:
        sparse.truncate(DEFAULT_LOCAL.weights.size)
    assert stretches(long, LOCAL, downloads) == segments(long)
    assert len(stretches(long, LOCAL, LocalTtsDownloads())[0][0]) <= 120


def test_the_paid_and_server_voices_keep_their_stretches() -> None:
    long = "This is one short sentence of the memo. " * 200

    for choice in (
        DeepgramTtsChoice("aura-2-thalia-en"),
        ServerTtsChoice("http://localhost:8000", "tts-1", "alloy"),
    ):
        assert stretches(long, choice, LocalTtsDownloads()) == segments(long)


@pytest.mark.parametrize(
    "opening",
    [
        "Your nine o'clock tomorrow morning, in the small room on the second floor, is with Dr. ",
        "Send the shorter version of the deck to all of the people on the second list first, e.g. ",
        "The signed copy of the renewal that we were waiting for since last week came from J. ",
    ],
)
def test_a_stretch_never_ends_at_a_full_stop_inside_a_sentence(opening: str) -> None:
    cut, _ = stretches(
        opening + "Patel and then the rest of the sentence goes on. " * 3,
        LOCAL,
        LocalTtsDownloads(),
    )

    assert not cut[0].endswith(opening.split()[-1])


def test_no_local_stretch_is_without_a_word_the_voice_can_say() -> None:
    mixed = (
        ("\u4f60\u597d\u3002" * 60)
        + " Then we met Jo. "
        + ("\U0001f642 " * 200)
        + "And left. " * 30
    )

    cut, _ = stretches(mixed + "\u2705 " * 90, LOCAL, LocalTtsDownloads())

    assert all(any(c.isascii() and c.isalnum() for c in stretch) for stretch in cut)
    assert stretches("\U0001f642 " * 100, LOCAL, LocalTtsDownloads())[0] == [
        "\U0001f642 " * 99 + "\U0001f642"
    ]


def test_every_word_is_spoken_once_whatever_the_text() -> None:
    seeded = random.Random(1225)
    pieces = [
        *"abZ09 \n\t.,;:!?\u2014\u2026\"')(\u201d",
        "Dr. ",
        "e.g. ",
        "word ",
        "Go on. ",
        "\u597d",
        "x" * 130,
    ]
    for _ in range(3_000):
        text = "".join(seeded.choices(pieces, k=seeded.randint(1, 400)))
        whole, truncated = segments(text)

        cut, also_truncated = stretches(text, LOCAL, LocalTtsDownloads())

        assert _squeezed("".join(cut)) == _squeezed("".join(whole))
        assert truncated == also_truncated
        assert all(cut) and all(stretch == stretch.strip() for stretch in cut)


def test_speech_kept_before_the_stretches_were_cut_finer_is_never_played_for_other_words(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)

    async def fake_local_speak(text: str, *_: Any) -> bytes:
        return f"ID3:{text}".encode()

    def _noop_prefetch(_self: LocalTtsDownloads, _model: Any) -> None:
        return None

    monkeypatch.setattr(local_tts, "speak", fake_local_speak)
    monkeypatch.setattr(LocalTtsDownloads, "prefetch", _noop_prefetch)
    fake_openai.reply(memo("This is one short sentence of the memo. " * 20))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Send me a voice note summarising my day")
    named = {"session_id": session, "tool_call_id": "memo"}
    with closing(connect()) as database:
        for segment in range(5):
            voice_memo_audio.keep(
                database, session, "memo", segment, "kokoro-82m-onnx:af_heart", b"ID3:old", now=0
            )

    words = rpc.call("voice_memo.segments", named)["segments"]
    played = [
        base64.b64decode(rpc.call("voice_memo.audio", {**named, "segment": segment})["data"])
        for segment in range(len(words))
    ]

    assert len(words) > 2
    assert played == [f"ID3:{stretch}".encode() for stretch in words]


def test_playing_a_memo_without_deepgram_key_speaks_locally_for_free(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    spoken_calls: list[tuple[str, str]] = []

    async def fake_local_speak(text: str, voice_id: str, model: Any, downloads: Any) -> bytes:
        spoken_calls.append((text, voice_id))
        return f"ID3-local:{voice_id}:{text}".encode()

    def _noop_prefetch(_self: local_tts.LocalTtsDownloads, _model: Any) -> None:
        return None

    monkeypatch.setattr(local_tts, "speak", fake_local_speak)
    monkeypatch.setattr(local_tts.LocalTtsDownloads, "prefetch", _noop_prefetch)
    fake_openai.reply(memo())
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Send me a voice note summarising my day")
    named = {"session_id": session, "tool_call_id": "memo"}

    first = rpc.call("voice_memo.audio", {**named, "segment": 0})
    again = rpc.call("voice_memo.audio", {**named, "segment": 0})

    assert first == again
    assert first["media_type"] == "audio/mpeg"
    assert base64.b64decode(first["data"]) == f"ID3-local:af_heart:{MEMO}".encode()
    assert spoken_calls == [(MEMO, "af_heart")]
    with closing(connect()) as database:
        rows = database.execute(
            "SELECT actual_usd FROM call_allowances WHERE task_id IS NULL"
        ).fetchall()
        [speech] = traces.side_calls(database)
    assert rows == []
    assert speech.usage.cost_usd == 0.0
    assert speech.status == "answered"


def test_playing_a_memo_through_local_tts_server_returns_server_audio(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    config.save_tts_server("http://127.0.0.1:8000", model="qwen3-tts", voice="narrator")
    seen: list[httpx.Request] = []

    def serve(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            content=b"RIFF\x24\x00\x00\x00WAVEfmt -voicebox",
            headers={"content-type": "audio/wav"},
        )

    monkeypatch.setattr(
        tts_server,
        "http_client",
        lambda timeout=60.0: httpx.AsyncClient(transport=httpx.MockTransport(serve)),
    )
    fake_openai.reply(memo())
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Send me a voice note summarising my day")
    named = {"session_id": session, "tool_call_id": "memo"}

    first = rpc.call("voice_memo.audio", {**named, "segment": 0})
    again = rpc.call("voice_memo.audio", {**named, "segment": 0})

    assert first == again
    assert first["media_type"] == "audio/wav"
    assert base64.b64decode(first["data"]).startswith(b"RIFF")
    assert len(seen) == 1
    assert json.loads(seen[0].content) == {
        "model": "qwen3-tts",
        "input": MEMO,
        "voice": "narrator",
        "response_format": "mp3",
    }


def test_failed_memo_audio_cleans_up_lock_and_serializes_concurrent_waiters(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    fake_openai.reply(memo())
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Send me a voice note summarising my day")
    params = VoiceMemoAudioParams(session_id=session, tool_call_id="memo", segment=0)

    async def scenario() -> None:
        first_in = asyncio.Event()
        release_first = asyncio.Event()
        second_in = asyncio.Event()
        release_second = asyncio.Event()
        calls = 0

        async def scripted_speak(*_args: Any, **_kwargs: Any) -> tuple[bytes, str]:
            nonlocal calls
            calls += 1
            if calls == 1:
                first_in.set()
                await release_first.wait()
                raise ApiRpcError(voice_memos.RpcErrorCode.UNAVAILABLE, "temporary outage")
            if calls == 2:
                second_in.set()
                await release_second.wait()
                return b"ID3-cached-audio", "audio/mpeg"
            return b"ID3-duplicate-audio", "audio/mpeg"

        monkeypatch.setattr(voice_memos, "_speak", scripted_speak)
        with closing(connect()) as database:
            accounts = SimpleNamespace(
                tts_downloads=local_tts.LocalTtsDownloads(),
                clock=lambda: datetime(2026, 10, 9, 15, 0, tzinfo=UTC),
            )
            conn: Any = SimpleNamespace(
                database=database,
                accounts=accounts,
                now=lambda: 1_791_558_000.0,
            )

            t0 = asyncio.create_task(voice_memos.memo_audio(conn, params))
            await first_in.wait()
            release_first.set()
            with pytest.raises(ApiRpcError):
                await t0
            assert (
                voice_memos._making == {}  # pyright: ignore[reportPrivateUsage] - test verifies lock cleanup
            )

            calls = 0
            first_in.clear()
            release_first.clear()
            t1 = asyncio.create_task(voice_memos.memo_audio(conn, params))
            await first_in.wait()
            t2 = asyncio.create_task(voice_memos.memo_audio(conn, params))
            await asyncio.sleep(0)
            release_first.set()
            with pytest.raises(ApiRpcError):
                await t1

            await second_in.wait()
            t3 = asyncio.create_task(voice_memos.memo_audio(conn, params))
            await asyncio.sleep(0)
            release_second.set()
            r2, r3 = await asyncio.gather(t2, t3)

        assert calls == 2
        assert base64.b64decode(r2.data) == b"ID3-cached-audio"
        assert base64.b64decode(r3.data) == b"ID3-cached-audio"
        assert (
            voice_memos._making == {}  # pyright: ignore[reportPrivateUsage] - test verifies lock cleanup
        )

    asyncio.run(scenario())
