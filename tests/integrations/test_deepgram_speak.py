"""A stretch of a voice memo spoken by Deepgram's Speak API: the words as JSON, the Aura-2 voice,
MP3 and `mip_opt_out` in the query, and a refusal or silence said in the user's words."""

import httpx
import pytest

from atlas.integrations import deepgram_speak
from atlas.integrations.deepgram_speak import SpeakFailed, speak


def answering(monkeypatch: pytest.MonkeyPatch, response: httpx.Response) -> list[httpx.Request]:
    asked: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return response

    monkeypatch.setenv("DEEPGRAM_API_KEY", "dg-key")
    monkeypatch.setattr(
        deepgram_speak,
        "http_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(answer)),
    )
    return asked


@pytest.mark.anyio
async def test_the_words_are_spoken_as_mp3_in_the_voice_asked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked = answering(monkeypatch, httpx.Response(200, content=b"ID3 audio"))

    audio = await speak("Hello there.", "aura-2-orion-en")

    [request] = asked
    assert audio == b"ID3 audio"
    assert (request.method, str(request.url.copy_with(query=None))) == (
        "POST",
        "https://api.deepgram.com/v1/speak",
    )
    assert dict(request.url.params) == {
        "model": "aura-2-orion-en",
        "encoding": "mp3",
        "mip_opt_out": "true",
    }
    assert request.content == b'{"text":"Hello there."}'


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status", "words"), [(401, "refused its key"), (429, "busy"), (500, "didn't answer")]
)
async def test_a_refusal_is_said_in_the_users_words(
    monkeypatch: pytest.MonkeyPatch, status: int, words: str
) -> None:
    answering(monkeypatch, httpx.Response(status))

    with pytest.raises(SpeakFailed, match=words):
        await speak("Hello there.", "aura-2-thalia-en")


@pytest.mark.anyio
async def test_too_many_words_or_no_key_speak_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = answering(monkeypatch, httpx.Response(200, content=b"ID3"))

    with pytest.raises(SpeakFailed, match="1 to 2000"):
        await speak("a" * 2_001, "aura-2-thalia-en")
    monkeypatch.delenv("DEEPGRAM_API_KEY")
    with pytest.raises(SpeakFailed, match="isn't set up"):
        await speak("Hello.", "aura-2-thalia-en")
    assert asked == []


def test_a_stretch_costs_aura_2s_list_price() -> None:
    assert deepgram_speak.cost("a" * 1_000) == pytest.approx(0.030)
