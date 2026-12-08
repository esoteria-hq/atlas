"""Disposable Settings › Language run: Atlas's own model scripted, and the providers a user brings a
key to scripted too (`tests/fakes/fake_model_providers.py`), so saving a key, a refused key and a
chat on the user's key run through the real engine and UI with no real provider. On Gemini, a
message asking Atlas to remember something is answered with an UpdateMemory call, two more keys
stand for a free tier at its limit: Google takes each, then answers every call with its 429 for
the day's or the minute's quota, and one for a model too busy: every call answered with Google's
503 "high demand", each logged as a turn or a side call to `stand-in-gemini-calls.log` in the
profile's home, so a run can count the tries. Each provider lists its models for the good key as
its API reference documents (`tests/fakes/provider_model_lists.py`), Gemini's with `NEW_FAMILY`
added, and Save's try refuses `MISSING` as no such model and `TOOLLESS` and `NEW_FAMILY` as taking
no tools."""

import argparse
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx2
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from fixture_model import scripted_model  # beside this file, on the script's path

from atlas import paths
from atlas.api.app import create_app
from atlas.harness import own_model
from tests.fakes.fake_model_providers import GOOGLE, HIGH_DEMAND, FakeProviders, Quota, ToolUse
from tests.fakes.provider_model_lists import GEMINI_HOST, GEMINI_LIST
from tests.fakes.side_calls import is_auto_review_call, is_coordinator_call, is_side_call

# The one key the scripted providers take, for each of them; any other is refused.
GOOD_KEY = "sk-verify-own-key-that-works"
# Gemini keys Google takes whose free allowance is used up: for today, or for this minute.
USED_UP_TODAY = "AIza-verify-free-allowance-used-up-today"
LIMIT_THIS_MINUTE = "AIza-verify-free-limit-this-minute"
# A Gemini key Google takes whose model answers every call as too busy.
TOO_BUSY = "AIza-verify-model-too-busy"
# A model name with a typo, which no provider has, and a model that takes no tools.
MISSING = "claude-sonet-5-5"
TOOLLESS = "some-lab/roleplay-13b"
# A Gemini model of a family Atlas's name rules don't know, which takes no tools.
NEW_FAMILY = "gemini-4-chorus"
# What the user's own model answers in a chat, and Atlas's own model, so each says whose it is.
ON_THE_USERS_KEY = "This answer came from your own model key."
ON_ATLASS_KEY = "This answer came from Atlas's own model."
NOTED = "Noted: you prefer meetings after 10am."


def _a_chats_turn(body: dict[str, Any]) -> bool:
    return bool(body.get("tools")) and not (
        is_side_call(body) or is_auto_review_call(body) or is_coordinator_call(body)
    )


@dataclass
class _Gemini(httpx2.AsyncBaseTransport):
    """The scripted providers, with Gemini's free tier at its limit for the two keys above, and
    a request to remember answered by saving it."""

    providers: FakeProviders
    calls_log: Path

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        key = request.headers.get("x-goog-api-key")
        if request.url.host == GOOGLE and key == TOO_BUSY:
            if request.method == "GET":
                return httpx2.Response(200, json={"models": []})
            kind = "turn" if "tools" in json.loads(request.content) else "side"
            with self.calls_log.open("a") as log:
                log.write(f"{time.time():.1f} {kind} {request.url.path} 503\n")
            return HIGH_DEMAND.answer()
        if request.url.host == GOOGLE and key in (USED_UP_TODAY, LIMIT_THIS_MINUTE):
            if request.method == "GET":
                return httpx2.Response(200, json={"models": []})
            per = "day" if key == USED_UP_TODAY else "minute"
            return Quota(per, retry_delay="20s").answer()
        if request.url.host == GOOGLE and request.method == "POST":
            if _asked_to_remember(json.loads(request.content)):
                self.providers.reply(
                    ToolUse(
                        "UpdateMemory",
                        {
                            "action": "write",
                            "section": "Preferences",
                            "fact": "Prefers meetings after 10am.",
                            "users_word": "I prefer meetings after 10am",
                        },
                        id="",
                    )
                )
            elif _a_function_result_last(json.loads(request.content)):
                self.providers.reply(NOTED)
        return await self.providers.handle_async_request(request)


def _asked_to_remember(body: dict[str, Any]) -> bool:
    last = (body.get("contents") or [{}])[-1]
    words = " ".join(str(part.get("text") or "") for part in last.get("parts") or [])
    return bool(body.get("tools")) and last.get("role") == "user" and "remember" in words.lower()


def _a_function_result_last(body: dict[str, Any]) -> bool:
    last = (body.get("contents") or [{}])[-1]
    return any("functionResponse" in part for part in last.get("parts") or [])


def app_factory():
    home = paths.atlas_home().resolve()
    if home.name != "home" or home.parent.parent != Path(__file__).resolve().parents[3] / ".verify":
        raise ValueError("This fixture requires a disposable verify-atlas profile.")
    providers = FakeProviders(keys={GOOD_KEY}, fallback=(ON_THE_USERS_KEY,))
    providers.missing.add(MISSING)
    providers.toolless.update({TOOLLESS, NEW_FAMILY})
    chorus = {**GEMINI_LIST["models"][0], "name": f"models/{NEW_FAMILY}", "baseModelId": NEW_FAMILY}
    providers.lists[f"{GEMINI_HOST}/v1beta/models"] = {
        "models": [*GEMINI_LIST["models"], {**chorus, "displayName": "Gemini 4 Chorus"}]
    }
    own_model.use_http(_Gemini(providers, home / "stand-in-gemini-calls.log"))
    model = scripted_model()
    model.fallback_reply(ON_ATLASS_KEY, when=_a_chats_turn)
    return create_app(
        openai=model.client(),
        learn_your_voice=False,
        run_briefs=False,
        own_work={"page_changes"},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
