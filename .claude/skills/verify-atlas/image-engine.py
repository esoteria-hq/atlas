"""Disposable Settings › Image run: Atlas's model scripted and the five image providers stand-ins
(`tests/fakes/fake_image_providers.py`), so setting a provider up, a refused key, choosing one, and
a picture made and shown in the chat run through the real engine and UI with no real provider. The
stand-ins take only `GOOD_KEY`. A message asking for a picture is answered with a GenerateImage
call; the call's answer is said back as Atlas's reply: the tool's own error words when no picture
was made, else a line under the picture. Each provider request is logged to
`stand-in-image-calls.log` in the profile's home, so a run can see which provider made it."""

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx2
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from fixture_model import scripted_model  # beside this file, on the script's path

from atlas import paths
from atlas.api.app import create_app
from atlas.integrations import image_providers
from tests.fakes.fake_image_providers import FakeImageProviders
from tests.fakes.fake_openai import ToolCall, conversation
from tests.fakes.side_calls import is_side_call

type Json = dict[str, Any]

MADE = "Here is your picture."


@dataclass
class _Logged(FakeImageProviders):
    log: Path | None = None

    def answer(self, request: httpx2.Request) -> httpx2.Response:
        answered = super().answer(request)
        if self.log:
            with self.log.open("a") as log:
                log.write(f"{self.asked[-1]} {answered.status_code}\n")
        return answered


def _pictures(body: Json) -> tuple[Any, ...] | None:
    """A chat's picture: asked for, the call; answered, its outcome said."""
    if not body.get("tools") or is_side_call(body):
        return None
    items = conversation(body)
    last = items[-1] if items else {}
    if last.get("type") == "function_call_output" and str(last.get("call_id", "")).startswith(
        "picture-"
    ):
        made = json.loads(last["output"])
        said = made.get("error", MADE)
        return (ToolCall("SendToUser", {"content": said, "end_turn": True}, "said-picture"),)
    words = json.dumps(last.get("content")) if last.get("role") == "user" else ""
    if "picture" not in words.lower():
        return None
    asked = {"description": "A red fox's head on snow under a blue sky.", "filename": "red-fox"}
    turn = sum(1 for item in items if item.get("role") == "user")
    return (ToolCall("GenerateImage", asked, f"picture-{turn}"),)


def app_factory():
    home = paths.atlas_home().resolve()
    if home.name != "home" or home.parent.parent != Path(__file__).resolve().parents[3] / ".verify":
        raise ValueError("This fixture requires a disposable verify-atlas profile.")
    stand_in = _Logged(log=home / "stand-in-image-calls.log")
    image_providers.http_client = stand_in.client
    image_providers.POLL_SECONDS = 0.2
    model = scripted_model()
    model.play(_pictures)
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
