"""A video the user drops into chat."""

import base64
import json
import mimetypes
import time
from contextlib import closing
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.harness import gemini_transport
from atlas.store import message_files
from atlas.store.db import connect
from tests.api.google_accounts import connect_google
from tests.api.message_uploads import upload
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_audio_message_files import FakeTranscriber
from tests.api.test_ws_message_files import send
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.google_data import DriveFile, Mail
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD

VIDEO = b"\x00\x00\x00\x18ftypmp42 a short demo"
_WATCH = "Describe what is happening in the attached video, in detail."


@pytest.fixture
def transcriber() -> FakeTranscriber:
    return FakeTranscriber()


@pytest.fixture
def app_options(transcriber: FakeTranscriber) -> dict[str, Any]:
    return {"transcriber": transcriber}


@pytest.fixture
def gemini(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
    calls: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        said = "0:00 A person opens the pricing page; 0:12 the screen reads 'Pro $49'."
        reply = {
            "candidates": [{"content": {"parts": [{"text": said}]}}],
            "usageMetadata": {"promptTokenCount": 1200, "candidatesTokenCount": 9},
        }
        return httpx.Response(200, json=reply)

    transport = httpx.MockTransport(answer)
    monkeypatch.setattr(gemini_transport, "client", lambda: httpx.AsyncClient(transport=transport))
    return calls


def _watch(file_id: str, call_id: str, **more: object) -> ToolCall:
    return ToolCall(
        "Task",
        {
            "subagent_type": "watchVideo",
            "description": "The demo video",
            "prompt": _WATCH,
            "file_attachments": [{"message_file_id": file_id}],
            "run_in_background": False,
            **more,
        },
        call_id=call_id,
    )


def _output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    *_, item = (
        item
        for body in fake_openai.requests
        for item in conversation(body)
        if item.get("call_id") == call_id and item["type"] == "function_call_output"
    )
    return json.loads(item["output"])


def _asks(fake_openai: FakeOpenAI, rpc: Rpc, session: str, call: ToolCall, words: str) -> None:
    fake_openai.reply(call, when=lambda body: not is_side_call(body))
    fake_openai.reply("Answered.", when=lambda body: not is_side_call(body))
    send(rpc, session, words, [])
    deadline = time.monotonic() + HANG_GUARD
    while any(t["status"] in {"ready", "running"} for t in rpc.call("task.list")["tasks"]):
        assert time.monotonic() < deadline
        time.sleep(0.05)


def test_nothing_runs_when_a_video_is_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, transcriber: FakeTranscriber, gemini: list[httpx.Request]
) -> None:
    session = rpc.call("session.create")["session_id"]
    video = upload(rpc, session, "demo.mp4", VIDEO, "video/mp4", chunk=len(VIDEO))
    fake_openai.reply("Got your demo.")

    send(rpc, session, "Here's the demo.", [video])

    assert transcriber.heard == [] and gemini == []


def test_the_first_question_hears_the_video_once_and_watchvideo_watches_it_with_the_transcript(
    fake_openai: FakeOpenAI, rpc: Rpc, transcriber: FakeTranscriber, gemini: list[httpx.Request]
) -> None:
    session = rpc.call("session.create")["session_id"]
    video = upload(rpc, session, "demo.mp4", VIDEO, "video/mp4", chunk=len(VIDEO))

    _asks(fake_openai, rpc, session, _watch(video, "first"), "What does the demo show?")
    first = _output(fake_openai, "first")
    resumed = {"resume": first["subagent_id"]} if "subagent_id" in first else {}
    _asks(fake_openai, rpc, session, _watch(video, "second", **resumed), "What's the Pro price?")

    assert transcriber.heard == [(VIDEO, "video/mp4")]
    parts = json.loads(gemini[0].content)["contents"][0]["parts"]
    words = json.dumps(parts)
    assert "The price is too high for this quarter." in words and "Speaker 2" in words
    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": video}, call_id="read"))
    fake_openai.reply("Done.")
    send(rpc, session, "Read it back.", [])
    read = _output(fake_openai, "read")
    assert "The price is too high for this quarter." in read["text"]
    assert "Pro $49" in json.dumps(read["answers"])
    assert transcriber.heard == [(VIDEO, "video/mp4")]


def test_a_failing_video_model_comes_back_as_a_plain_error(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    transcriber: FakeTranscriber,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
    transport = httpx.MockTransport(
        lambda _: httpx.Response(400, json={"error": {"code": 400, "message": "Bad video."}})
    )
    monkeypatch.setattr(gemini_transport, "client", lambda: httpx.AsyncClient(transport=transport))
    session = rpc.call("session.create")["session_id"]
    video = upload(rpc, session, "demo.mp4", VIDEO, "video/mp4", chunk=len(VIDEO))

    _asks(fake_openai, rpc, session, _watch(video, "first"), "What does the demo show?")

    assert "error" in _output(fake_openai, "first")


def test_deleting_the_chat_deletes_the_video_its_transcript_and_its_answers(
    fake_openai: FakeOpenAI, rpc: Rpc, transcriber: FakeTranscriber, gemini: list[httpx.Request]
) -> None:
    session = rpc.call("session.create")["session_id"]
    video = upload(rpc, session, "demo.mp4", VIDEO, "video/mp4", chunk=len(VIDEO))
    _asks(fake_openai, rpc, session, _watch(video, "first"), "What does the demo show?")

    rpc.call("session.delete", {"session_id": session})

    with closing(connect()) as database:
        assert message_files.in_session(database, session, video) is None
        assert database.execute("SELECT count(*) FROM video_answers").fetchone()[0] == 0


def _clip(seconds: int) -> bytes:
    import subprocess
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "clip.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"testsrc=duration={seconds}:size=160x120:rate=10",
                "-pix_fmt",
                "yuv420p",
                "-g",
                "10",
                str(out),
            ],
            check=True,
        )
        return out.read_bytes()


def _parted(monkeypatch: pytest.MonkeyPatch) -> None:
    from atlas.tools import video_parts

    monkeypatch.setattr(video_parts, "PART_SECONDS", 2)


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg cuts long videos")
def test_a_long_video_is_watched_in_parts_with_times_true_to_the_whole(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    transcriber: FakeTranscriber,
    gemini: list[httpx.Request],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _parted(monkeypatch)
    clip = _clip(6)
    session = rpc.call("session.create")["session_id"]
    video = upload(rpc, session, "call.mp4", clip, "video/mp4", chunk=len(clip))

    _asks(fake_openai, rpc, session, _watch(video, "first"), "What happens in the call?")

    assert len(gemini) == 3
    said = json.dumps(_output(fake_openai, "first"))
    assert "0:12" in said and "0:14" in said and "0:16" in said
    sent = [json.dumps(json.loads(call.content)) for call in gemini]
    assert all(
        ["starts at 0:00" in sent[0], "starts at 0:02" in sent[1], "starts at 0:04" in sent[2]]
    )


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg cuts long videos")
def test_a_question_about_one_moment_watches_only_the_part_that_holds_it(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    transcriber: FakeTranscriber,
    gemini: list[httpx.Request],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _parted(monkeypatch)
    clip = _clip(6)
    session = rpc.call("session.create")["session_id"]
    video = upload(rpc, session, "call.mp4", clip, "video/mp4", chunk=len(clip))

    _asks(fake_openai, rpc, session, _watch(video, "first", at="0:03"), "What's on screen then?")

    [call] = gemini
    assert "starts at 0:02" in json.dumps(json.loads(call.content))


_WEB: dict[str, httpx.Response] = {}


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg cuts long videos")
def test_a_part_hears_its_own_lines_at_times_in_the_part(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    transcriber: FakeTranscriber,
    gemini: list[httpx.Request],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas.integrations.deepgram import Transcript, Turn

    _parted(monkeypatch)
    transcriber.transcript = Transcript(
        (Turn(1.0, "Speaker 1", "Hello."), Turn(3.0, "Speaker 2", "Pro is $49.")), seconds=6.0
    )
    clip = _clip(6)
    session = rpc.call("session.create")["session_id"]
    video = upload(rpc, session, "call.mp4", clip, "video/mp4", chunk=len(clip))

    _asks(fake_openai, rpc, session, _watch(video, "first", at="0:03"), "What's the price?")

    [call] = gemini
    sent = json.dumps(json.loads(call.content))
    assert "Speaker 2 (0:01): Pro is $49." in sent
    assert "Hello." not in sent and "0:00:03" not in sent


def _matroska(seconds: int, sound: str = "aac") -> bytes:
    import subprocess
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as folder:
        said = Path(folder) / "said.srt"
        said.write_text("1\n00:00:00,000 --> 00:00:01,000\nHello.\n")
        out = Path(folder) / "clip.mkv"
        subprocess.run(
            [
                *("ffmpeg", "-loglevel", "error", "-f", "lavfi"),
                *("-i", f"testsrc=duration={seconds}:size=160x120:rate=10"),
                *("-f", "lavfi", "-i", f"sine=duration={seconds}", "-i", str(said)),
                *("-map", "0", "-map", "1", "-map", "2", "-c:v", "libx264", "-g", "10"),
                *("-c:a", sound, "-c:s", "srt", str(out)),
            ],
            check=True,
        )
        return out.read_bytes()


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg cuts long videos")
def test_a_long_matroska_video_with_subtitles_is_watched_in_parts_of_its_own_kind(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    transcriber: FakeTranscriber,
    gemini: list[httpx.Request],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mimetypes.init()
    monkeypatch.setitem(mimetypes.types_map, ".mkv", "video/matroska")
    _parted(monkeypatch)
    clip = _matroska(6)
    session = rpc.call("session.create")["session_id"]
    video = upload(rpc, session, "call.mkv", clip, "video/x-matroska", chunk=len(clip))

    _asks(fake_openai, rpc, session, _watch(video, "first"), "What happens in the call?")

    assert "error" not in _output(fake_openai, "first") and len(gemini) == 3
    sent = [
        part["inline_data"]
        for call in gemini
        for part in json.loads(call.content)["contents"][0]["parts"]
        if "inline_data" in part
    ]
    assert [each["mime_type"] for each in sent] == ["video/x-matroska"] * 3
    assert all(base64.b64decode(each["data"])[:4] == b"\x1a\x45\xdf\xa3" for each in sent)


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg cuts long videos")
def test_a_video_ffmpeg_cant_cut_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    from atlas.tools import video_parts

    monkeypatch.setattr(video_parts, "PART_SECONDS", 2)
    # A-law sound, which an MP4 part can't carry.
    clip = _matroska(6, sound="pcm_alaw")

    with pytest.raises(ValueError, match="couldn't split"):
        video_parts.parts(clip, ".mp4")


def test_each_question_about_a_video_is_kept_as_asked_with_its_own_answer(
    fake_openai: FakeOpenAI, rpc: Rpc, transcriber: FakeTranscriber, gemini: list[httpx.Request]
) -> None:
    from atlas.store import video_answers

    session = rpc.call("session.create")["session_id"]
    video = upload(rpc, session, "demo.mp4", VIDEO, "video/mp4", chunk=len(VIDEO))
    _asks(fake_openai, rpc, session, _watch(video, "first"), "What does the demo show?")
    first = _output(fake_openai, "first")
    again = _watch(video, "second", resume=first["subagent_id"], prompt="What's the Pro price?")
    _asks(fake_openai, rpc, session, again, "What's the Pro price?")

    with closing(connect()) as database:
        kept = video_answers.of_file(database, video)
    assert [answer.question for answer in kept] == [_WATCH, "What's the Pro price?"]
    assert all("Pro $49" in answer.answer for answer in kept)


def test_one_subagent_watching_two_videos_keeps_its_answer_with_each(
    fake_openai: FakeOpenAI, rpc: Rpc, transcriber: FakeTranscriber, gemini: list[httpx.Request]
) -> None:
    from atlas.store import video_answers

    session = rpc.call("session.create")["session_id"]
    demo = upload(rpc, session, "demo.mp4", VIDEO, "video/mp4", chunk=len(VIDEO))
    other = VIDEO + b" and the pricing walk-through"
    pricing = upload(rpc, session, "pricing.mp4", other, "video/mp4", chunk=len(other))
    both = _watch(
        demo, "first", file_attachments=[{"message_file_id": demo}, {"message_file_id": pricing}]
    )

    _asks(fake_openai, rpc, session, both, "What do the two videos show?")

    with closing(connect()) as database:
        kept = [video_answers.of_file(database, each) for each in (demo, pricing)]
    assert [[answer.question for answer in answers] for answers in kept] == [[_WATCH], [_WATCH]]


@pytest.fixture
def links(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    from atlas.integrations import public_address, video_links

    fetched: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        fetched.append(request)
        return _WEB.get(request.url.path) or httpx.Response(
            200, content=VIDEO, headers={"content-type": "video/mp4"}
        )

    async def public(host: str, port: int) -> list[str]:
        return ["93.184.215.14"]

    web = public_address.PublicOnly(httpx.MockTransport(answer), look_up=public)
    monkeypatch.setattr(video_links, "transport", lambda: web)
    _WEB.clear()
    return fetched


def _watch_link(url: str, call_id: str) -> ToolCall:
    return ToolCall(
        "Task",
        {
            "subagent_type": "watchVideo",
            "description": "The linked video",
            "prompt": _WATCH,
            "video_url": url,
            "run_in_background": False,
        },
        call_id=call_id,
    )


def test_a_public_youtube_link_goes_to_the_video_model_as_a_link_with_no_download(
    fake_openai: FakeOpenAI, rpc: Rpc, gemini: list[httpx.Request], links: list[httpx.Request]
) -> None:
    session = rpc.call("session.create")["session_id"]
    url = "https://www.youtube.com/watch?v=9hE5-98ZeCg"

    _asks(fake_openai, rpc, session, _watch_link(url, "first"), "What's in this talk?")

    [call] = gemini
    parts = json.loads(call.content)["contents"][0]["parts"]
    assert {"file_data": {"file_uri": url}} in parts
    assert links == []


def test_a_direct_video_link_is_downloaded_once_kept_and_watched(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    transcriber: FakeTranscriber,
    gemini: list[httpx.Request],
    links: list[httpx.Request],
) -> None:
    session = rpc.call("session.create")["session_id"]
    url = "https://cdn.acme.com/demo.mp4"

    _asks(fake_openai, rpc, session, _watch_link(url, "first"), "What does the demo show?")

    assert [str(request.url) for request in links] == [url]
    parts = json.loads(gemini[0].content)["contents"][0]["parts"]
    assert any(part.get("inline_data", {}).get("mime_type") == "video/mp4" for part in parts)
    assert transcriber.heard == [(VIDEO, "video/mp4")]
    with closing(connect()) as database:
        kept = database.execute(
            "SELECT name FROM message_files WHERE session_id=?", (session,)
        ).fetchall()
    assert kept == [("demo.mp4",)]


@pytest.mark.parametrize("inside", ["https://127.0.0.1/demo.mp4", "https://169.254.169.254/x"])
def test_a_video_link_redirected_inside_the_network_is_never_fetched(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    gemini: list[httpx.Request],
    links: list[httpx.Request],
    inside: str,
) -> None:
    _WEB["/demo.mp4"] = httpx.Response(302, headers={"location": inside})
    session = rpc.call("session.create")["session_id"]

    _asks(fake_openai, rpc, session, _watch_link("https://cdn.acme.com/demo.mp4", "first"), "?")

    assert "couldn't download" in _output(fake_openai, "first")["error"]
    assert [request.url.host for request in links] == ["cdn.acme.com"]
    assert gemini == [] and _kept_in(session) == []


def test_a_video_link_that_answers_with_a_page_is_refused_whatever_its_name(
    fake_openai: FakeOpenAI, rpc: Rpc, gemini: list[httpx.Request], links: list[httpx.Request]
) -> None:
    _WEB["/demo.mp4"] = httpx.Response(302, headers={"location": "https://acme.com/sign-in"})
    _WEB["/sign-in"] = httpx.Response(200, text="<html>Sign in</html>")
    session = rpc.call("session.create")["session_id"]

    _asks(fake_openai, rpc, session, _watch_link("https://cdn.acme.com/demo.mp4", "first"), "?")

    assert "isn't a video file" in _output(fake_openai, "first")["error"]
    assert gemini == [] and _kept_in(session) == []


def test_a_youtube_link_is_never_cut_as_a_file(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    gemini: list[httpx.Request],
    links: list[httpx.Request],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas.tools import video_parts

    monkeypatch.setattr(video_parts, "cuts", lambda: True)
    session = rpc.call("session.create")["session_id"]
    url = "https://youtu.be/9hE5-98ZeCg"

    _asks(fake_openai, rpc, session, _watch_link(url, "first"), "What's in this talk?")

    [call] = gemini
    assert {"file_data": {"file_uri": url}} in json.loads(call.content)["contents"][0]["parts"]


def test_a_video_page_is_left_to_the_cloud_computer_with_its_ways_out(
    fake_openai: FakeOpenAI, rpc: Rpc, gemini: list[httpx.Request], links: list[httpx.Request]
) -> None:
    session = rpc.call("session.create")["session_id"]

    _asks(
        fake_openai,
        rpc,
        session,
        _watch_link("https://www.loom.com/share/abc123", "first"),
        "What's in this Loom?",
    )

    error = _output(fake_openai, "first")["error"]
    assert "computerUse" in error and "download" in error
    assert "transcript" in error and "Take over" in error
    assert gemini == [] and links == []


_ACCOUNT = "rowan@example.com"


def _watch_shape(shape: Json, call_id: str, **more: object) -> ToolCall:
    return ToolCall(
        "Task",
        {
            "subagent_type": "watchVideo",
            "description": "The demo video",
            "prompt": _WATCH,
            "file_attachments": [shape],
            "run_in_background": False,
            **more,
        },
        call_id=call_id,
    )


def _kept_in(session: str) -> list[str]:
    with closing(connect()) as database:
        return [
            row[0]
            for row in database.execute(
                "SELECT name FROM message_files WHERE session_id=?", (session,)
            )
        ]


def _connect_google_for_video(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Connect Google without GEMINI_API_KEY active; direct Gemini API is blocked at connect."""
    with monkeypatch.context() as without_gemini:
        without_gemini.delenv("GEMINI_API_KEY", raising=False)
        connect_google(rpc, browser, fake_google, _ACCOUNT)


def test_a_video_in_drive_is_watched_and_a_second_question_resumes_the_same_subagent(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    transcriber: FakeTranscriber,
    gemini: list[httpx.Request],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _connect_google_for_video(rpc, browser, fake_google, monkeypatch)
    fake_google.drive(_ACCOUNT).add(DriveFile("demo", "demo.mp4", "video/mp4", content=VIDEO))
    session = rpc.call("session.create")["session_id"]
    shape = {"file_id": "demo"}

    _asks(fake_openai, rpc, session, _watch_shape(shape, "first"), "What does the demo show?")
    first = _output(fake_openai, "first")
    again = _watch_shape(shape, "second", resume=first["subagent_id"])
    _asks(fake_openai, rpc, session, again, "And the price on screen?")

    assert "error" not in _output(fake_openai, "second")
    assert transcriber.heard == [(VIDEO, "video/mp4")]
    assert _kept_in(session) == ["demo.mp4"]
    assert len(gemini) == 2


def test_a_video_in_drive_bigger_than_one_chunk_is_kept_whole_and_watched(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    transcriber: FakeTranscriber,
    gemini: list[httpx.Request],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _connect_google_for_video(rpc, browser, fake_google, monkeypatch)
    big = VIDEO + bytes(range(256)) * 10_240
    fake_google.drive(_ACCOUNT).add(DriveFile("demo", "demo.mp4", "video/mp4", content=big))
    session = rpc.call("session.create")["session_id"]

    _asks(fake_openai, rpc, session, _watch_shape({"file_id": "demo"}, "first"), "What's on?")

    assert "error" not in _output(fake_openai, "first") and len(gemini) == 1
    assert transcriber.heard == [(big, "video/mp4")]
    assert _kept_in(session) == ["demo.mp4"]
    assert not list(paths.message_files_dir().glob("*.partial"))


def test_a_video_attached_to_an_email_is_watched(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    transcriber: FakeTranscriber,
    gemini: list[httpx.Request],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _connect_google_for_video(rpc, browser, fake_google, monkeypatch)
    fake_google.mailbox(_ACCOUNT).add(
        Mail(
            "t1",
            "Priya <priya@acme.com>",
            "Our demo",
            attachments=[("demo.mp4", len(VIDEO))],
            files={"demo.mp4": VIDEO},
        )
    )
    session = rpc.call("session.create")["session_id"]
    shape = {"message_id": "t1-1", "attachment_id": "att-demo.mp4"}

    _asks(fake_openai, rpc, session, _watch_shape(shape, "first"), "What does Priya's demo show?")

    assert "error" not in _output(fake_openai, "first")
    assert transcriber.heard == [(VIDEO, "video/mp4")] and len(gemini) == 1


def test_a_video_on_the_mac_is_watched(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    client: TestClient,
    transcriber: FakeTranscriber,
    gemini: list[httpx.Request],
) -> None:
    import hashlib
    from base64 import b64encode

    from tests.api.fake_mac import mac_on_the_line

    path = "~/Movies/demo.mp4"
    with mac_on_the_line(client, "mac_files") as mac:
        session = rpc.call("session.create")["session_id"]
        fake_openai.reply(
            _watch_shape({"mac_path": path}, "first"), when=lambda body: not is_side_call(body)
        )
        fake_openai.reply("Answered.", when=lambda body: not is_side_call(body))
        rpc.call(
            "prompt.submit", {"session_id": session, "text": "What does the demo on my Mac show?"}
        )
        ask = mac.next_ask()
        mac.answer(
            ask,
            {
                "path": path,
                "data": b64encode(VIDEO).decode(),
                "size": len(VIDEO),
                "end": True,
                "fingerprint": hashlib.sha256(VIDEO).hexdigest(),
                "changed": 1_791_460_800.0,
            },
        )
        rpc.events_until_complete()

    assert len(gemini) == 1
    assert transcriber.heard == [(VIDEO, "video/mp4")]
    assert _kept_in(session) == ["demo.mp4"]


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg cuts large videos")
@pytest.mark.parametrize("source", ["chat", "link"])
def test_a_video_above_the_inline_limit_is_watched_in_bounded_parts(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    gemini: list[httpx.Request],
    monkeypatch: pytest.MonkeyPatch,
    links: list[httpx.Request],
    source: str,
) -> None:
    from atlas.tools import subagents

    clip = _clip(6)
    limit = len(clip) // 2
    monkeypatch.setattr(subagents, "MOST_ATTACHED_BYTES", limit)
    session = rpc.call("session.create")["session_id"]
    if source == "chat":
        video = upload(rpc, session, "call.mp4", clip, "video/mp4", chunk=len(clip))
        watch = _watch(video, "bounded")
    else:
        _WEB["/call.mp4"] = httpx.Response(200, content=clip, headers={"content-type": "video/mp4"})
        watch = _watch_link("https://cdn.acme.com/call.mp4", "bounded")

    _asks(fake_openai, rpc, session, watch, "What happens in this call?")

    assert gemini, _output(fake_openai, "bounded")
    for request in gemini:
        for message in json.loads(request.content)["contents"]:
            for part in message["parts"]:
                if "inline_data" in part:
                    assert len(base64.b64decode(part["inline_data"]["data"])) <= limit


def test_videoreview_above_the_inline_limit_is_watched_in_bounded_parts(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    gemini: list[httpx.Request],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas.tools import subagents, video_parts

    big = VIDEO * 4
    limit = len(VIDEO) * 2

    def fake_parts(_content: bytes, _ending: str, *, most_bytes: int) -> list[video_parts.Part]:
        assert most_bytes == limit
        return [
            video_parts.Part(0.0, 3.0, VIDEO),
            video_parts.Part(3.0, 6.0, VIDEO),
        ]

    monkeypatch.setattr(subagents, "MOST_ATTACHED_BYTES", limit)
    monkeypatch.setattr(video_parts, "cuts", lambda: True)
    monkeypatch.setattr(video_parts, "parts", fake_parts)
    session = rpc.call("session.create")["session_id"]
    video = upload(rpc, session, "draft.mp4", big, "video/mp4", chunk=len(big))
    review = ToolCall(
        "Task",
        {
            "subagent_type": "videoReview",
            "description": "Review the draft video",
            "prompt": "Check for visual issues.",
            "file_attachments": [{"message_file_id": video}],
        },
        call_id="bounded-review",
    )

    _asks(fake_openai, rpc, session, review, "Review this video draft.")

    assert len(gemini) == 2, _output(fake_openai, "bounded-review")
    for request in gemini:
        body = json.loads(request.content)
        assert body["systemInstruction"]["parts"][0]["text"].startswith(
            "You are Atlas running as the videoReview Subagent"
        )
