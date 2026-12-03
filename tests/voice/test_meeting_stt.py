"""Stereo transcript words retain time, local speaker identities and the user's separate channel;
the transcript says whether the mic heard the far end through the speakers."""

import logging
from pathlib import Path

import httpx
import pytest

from atlas.integrations.deepgram import ListenFailed
from atlas.voice.meeting_stt import DeepgramMeetings, turns_from
from tests.voice.audio import bled, voice, write


def word(at: float, text: str, speaker: int = 0) -> dict[str, object]:
    return {"start": at, "end": at + 0.3, "word": text, "speaker": speaker}


def test_local_diarization_names_far_end_but_not_the_rep() -> None:
    result = turns_from(
        {
            "results": {
                "channels": [
                    {"alternatives": [{"words": [word(1, "Hello"), word(3, "Friday", 1)]}]},
                    {"alternatives": [{"words": [word(2, "Confirmed")]}]},
                ]
            }
        },
        [{"start": 0, "end": 2, "speaker": 3}, {"start": 2.5, "end": 4, "speaker": 4}],
    )
    assert result == [
        {"at_sec": 1, "speaker": "Speaker 4", "text": "Hello"},
        {"at_sec": 2, "speaker": "You", "text": "Confirmed"},
        {"at_sec": 3, "speaker": "Speaker 5", "text": "Friday"},
    ]


def test_words_outside_local_speaker_timeline_are_not_guessed() -> None:
    result = turns_from(
        stereo([word(50, "Tomorrow", 0)], []),
        [{"start": 0, "end": 1, "speaker": 0}],
    )
    assert result == [{"at_sec": 50, "speaker": "Unknown speaker", "text": "Tomorrow"}]


@pytest.mark.parametrize(
    "timeline",
    [
        [{"start": 0, "end": 1.1, "speaker": 0}],
        [{"start": 1, "end": 2, "speaker": 0}, {"start": 1, "end": 2, "speaker": 1}],
    ],
)
def test_weak_or_ambiguous_speaker_overlap_stays_unknown(timeline: list[dict[str, object]]) -> None:
    result = turns_from(stereo([word(1, "Tomorrow")], []), timeline)
    assert result == [{"at_sec": 1, "speaker": "Unknown speaker", "text": "Tomorrow"}]


def test_a_far_end_word_without_provider_speaker_is_unknown() -> None:
    unnamed: dict[str, object] = {"start": 1, "end": 1.3, "word": "Tomorrow"}
    assert turns_from(stereo([unnamed], []), []) == [
        {"at_sec": 1, "speaker": "Unknown speaker", "text": "Tomorrow"}
    ]


def test_unlabeled_mic_words_do_not_invent_another_speaker() -> None:
    mic = [word(i * 0.4, "First", 1) for i in range(20)]
    mic.extend({"start": i, "end": i + 0.3, "word": "Later"} for i in range(20, 40))

    result = turns_from(stereo([], mic), [])

    assert {turn["speaker"] for turn in result} == {"You"}


def test_nested_local_turns_cannot_hide_an_ambiguous_speaker() -> None:
    result = turns_from(
        stereo([word(50, "Tomorrow")], []),
        [
            {"start": 0, "end": 100, "speaker": 0},
            {"start": 5, "end": 6, "speaker": 0},
            {"start": 50, "end": 51, "speaker": 1},
        ],
    )
    assert result == [{"at_sec": 50, "speaker": "Unknown speaker", "text": "Tomorrow"}]


def test_cloud_speakers_are_the_fallback_and_echo_is_not_double_transcribed() -> None:
    far = [word(1, "send"), word(1.4, "the"), word(1.8, "quote", 1)]
    result = turns_from(
        {
            "results": {
                "channels": [
                    {"alternatives": [{"words": far}]},
                    {"alternatives": [{"words": [*far, word(3, "Yes")]}]},
                ]
            }
        },
        [],
    )
    assert [t["speaker"] for t in result] == ["Speaker 1", "Speaker 2", "You"]
    assert result[-1]["text"] == "Yes"


@pytest.mark.parametrize("reply", ["No", "No tomorrow", "No next Tuesday", "No make that tomorrow"])
def test_short_distinct_overlapping_replies_are_kept(reply: str) -> None:
    far = said(1, "we will send the quote today")
    mic = said(1.1, reply)
    turns = turns_from(stereo(far, mic), [])
    assert [turn["text"] for turn in turns if turn["speaker"] == "You"] == [reply]


def test_short_unmatched_overlaps_are_not_assumed_to_be_echo() -> None:
    # Live 2026-10-20 on laptop speakers: "twelve" under "12", "one hundred dollars" under "$100".
    far = [word(1, "a"), word(1.3, "12"), word(1.6, "seat"), word(3, "it's"), word(3.3, "$100")]
    mic = [
        word(1.35, "twelve"),
        word(3.25, "one"),
        word(3.45, "hundred"),
        word(3.6, "dollars"),
        word(6, "Yes,"),
        word(6.3, "that"),
        word(6.6, "works"),
    ]
    result = turns_from(
        {
            "results": {
                "channels": [{"alternatives": [{"words": far}]}, {"alternatives": [{"words": mic}]}]
            }
        },
        [],
    )
    assert [t for t in result if t["speaker"] == "You"] == [
        {"at_sec": 1.35, "speaker": "You", "text": "twelve"},
        {"at_sec": 3.25, "speaker": "You", "text": "one hundred dollars"},
        {"at_sec": 6, "speaker": "You", "text": "Yes, that works"},
    ]


def said(at: float, line: str) -> list[dict[str, object]]:
    """A line's words, one every 0.4 s from `at`."""
    return [word(at + 0.4 * i, text) for i, text in enumerate(line.split())]


def stereo(far: list[dict[str, object]], mic: list[dict[str, object]]) -> dict[str, object]:
    return {
        "results": {
            "channels": [{"alternatives": [{"words": far}]}, {"alternatives": [{"words": mic}]}]
        }
    }


def test_two_people_talking_at_once_read_as_two_whole_lines() -> None:
    # Live 2026-10-23: crosstalk came out a word a line, "He / We / bought a new couch. I / don't".
    far = said(1, "He bought a new couch. I told him.")
    mic = said(1.2, "We don't know about that one yet.")

    assert turns_from(stereo(far, mic), []) == [
        {"at_sec": 1, "speaker": "Speaker 1", "text": "He bought a new couch. I told him."},
        {"at_sec": 1.2, "speaker": "You", "text": "We don't know about that one yet."},
    ]


def test_a_pause_still_starts_a_new_line_and_a_long_stretch_breaks_at_a_sentence() -> None:
    far = [word(1, "Okay."), word(3, "So")]
    long = [word(10 + i, "Right." if i in (5, 31) else "and") for i in range(40)]

    turns = turns_from(stereo([*far, *long], []), [])

    assert [(t["at_sec"], t["text"].split()[0]) for t in turns] == [
        (1, "Okay."),
        (3, "So"),
        (10, "and"),
        (42, "and"),
    ]


def test_what_the_rep_said_to_atlas_during_the_call_is_left_out() -> None:
    # Live 2026-10-20 a Talk to Atlas question became a meeting turn and an open question.
    mic = [
        word(2, "Send"),
        word(2.3, "the"),
        word(2.6, "deck."),
        word(10, "What"),
        word(10.3, "is"),
    ]
    result = turns_from(
        {
            "results": {
                "channels": [{"alternatives": [{"words": []}]}, {"alternatives": [{"words": mic}]}]
            }
        },
        [],
        [{"start": 9.8, "end": 11}],
    )
    assert result == [{"at_sec": 2, "speaker": "You", "text": "Send the deck."}]


@pytest.mark.anyio
async def test_a_meeting_never_trains_deepgrams_models(tmp_path: Path) -> None:
    sent: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json={"results": {"channels": []}})

    audio = tmp_path / "take.m4a"
    audio.write_bytes(b"aac")
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        await DeepgramMeetings(key="dg-key", http=http).transcribe(audio, [], [])

    assert sent[0].url.params["mip_opt_out"] == "true"


@pytest.mark.anyio
async def test_a_meeting_listens_for_its_first_twelve_names_each_once(tmp_path: Path) -> None:
    sent: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json={"results": {"channels": []}})

    audio = tmp_path / "take.m4a"
    audio.write_bytes(b"aac")
    names = ["Priya Shah", "Acme Corp", "priya shah", *(f"Person {n}" for n in range(20))]
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        await DeepgramMeetings(key="dg-key", http=http).transcribe(audio, [], [], keyterms=names)

    assert sent[0].url.params.get_list("keyterm") == [
        "Priya Shah",
        "Acme Corp",
        *(f"Person {n}" for n in range(10)),
    ]


@pytest.mark.anyio
async def test_a_meeting_with_no_names_sends_no_keyterm(tmp_path: Path) -> None:
    sent: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json={"results": {"channels": []}})

    audio = tmp_path / "take.m4a"
    audio.write_bytes(b"aac")
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        await DeepgramMeetings(key="dg-key", http=http).transcribe(audio, [], [])

    assert "keyterm" not in sent[0].url.params


@pytest.mark.anyio
async def test_a_meeting_is_heard_with_speaker_bleed_cancelled_its_channels_apart(
    tmp_path: Path,
) -> None:
    sent: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        far = {"alternatives": [{"words": [word(1, "Hello")]}]}
        return httpx.Response(200, json={"results": {"channels": [far, {"alternatives": []}]}})

    audio = tmp_path / "recordings" / "take.m4a"
    audio.parent.mkdir()
    write(audio, [voice(1, 1), voice(2, 1)], "aac")
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        heard = await DeepgramMeetings(key="dg-key", http=http).transcribe(audio, [], [])

    assert sent[0].url.params["multichannel"] == "true"
    assert sent[0].headers["Content-Type"] == "audio/flac"
    assert sent[0].content.startswith(b"fLaC")
    assert heard.turns == [{"at_sec": 1, "speaker": "Speaker 1", "text": "Hello"}]
    assert heard.speaker_bleed is False
    assert [p.name for p in audio.parent.iterdir()] == ["take.m4a"]


@pytest.mark.anyio
async def test_a_meeting_whose_mic_heard_the_speakers_says_so(tmp_path: Path) -> None:
    far = voice(1, 6)
    audio = tmp_path / "take.m4a"
    write(audio, [far, bled(far, 0.06, 0.4)], "aac")
    empty = httpx.Response(200, json={"results": {"channels": []}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: empty)) as http:
        heard = await DeepgramMeetings(key="dg-key", http=http).transcribe(audio, [], [])

    assert heard.speaker_bleed is True


@pytest.mark.anyio
async def test_audio_the_canceller_cannot_read_is_heard_as_it_was(tmp_path: Path) -> None:
    sent: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json={"results": {"channels": []}})

    audio = tmp_path / "recordings" / "take.m4a"
    audio.parent.mkdir()
    audio.write_bytes(b"aac")
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        heard = await DeepgramMeetings(key="dg-key", http=http).transcribe(audio, [], [])

    assert sent[0].headers["Content-Type"] == "audio/mp4"
    assert sent[0].content == b"aac"
    assert heard.speaker_bleed is False
    assert [p.name for p in audio.parent.iterdir()] == ["take.m4a"]


@pytest.mark.anyio
async def test_a_meeting_deepgram_refuses_leaves_a_warning_naming_the_recording(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    audio = tmp_path / "5d0c0e1e-0000-4000-8000-000000000001.m4a"
    audio.write_bytes(b"aac")
    refusal = {"err_code": "INVALID_AUTH", "err_msg": "Invalid credentials."}

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(401, json=refusal))
    ) as http:
        with pytest.raises(ListenFailed):
            await DeepgramMeetings(key="dg-key", http=http).transcribe(audio, [], [])

    [line] = [record for record in caplog.records if "Deepgram meeting" in record.getMessage()]
    message = line.getMessage()
    assert line.levelno == logging.WARNING
    assert "Deepgram meeting 5d0c0e1e-0000-4000-8000-000000000001 failed" in message
    assert "closed HTTP 401 (Invalid credentials.)" in message
