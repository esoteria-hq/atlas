"""Disposable Settings › Image run: Atlas's model scripted and the five image providers stand-ins
(`tests/fakes/fake_image_providers.py`), so setting a provider up, a refused key, choosing one, and
a picture made and shown in the chat run through the real engine and UI with no real provider. The
stand-ins take only `GOOD_KEY`. A message asking for a picture is answered with a GenerateImage
call (naming an image model when the message does); where Atlas is to draw it, the scripted model
draws a fox with DrawPicture and passes on what the tool said to tell the user. The call's answer is
said back as Atlas's reply: the tool's own error words when no picture was made, else a line under
the picture. Each provider request is logged to `stand-in-image-calls.log` in the profile's home, so
a run can see which provider made it.

OpenRouter's page is played by `openrouter_page.py`, which hands this engine the approval through
`stand-in-openrouter-approved` in that home; `stand-in-openrouter-credit` there names what the
account has (`FakeImageProviders.credit`, "paid" with no file)."""

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import httpx2
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from fixture_model import scripted_model  # beside this file, on the script's path

from atlas import paths
from atlas.api.app import create_app
from atlas.integrations import image_providers
from tests.fakes.fake_image_providers import Credit, FakeImageProviders
from tests.fakes.fake_openai import ToolCall, conversation
from tests.fakes.side_calls import is_side_call

type Json = dict[str, Any]

MADE = "Here is your picture."
TELL = "Tell the user in one line, with the link: "
FOX = """<style>body{margin:0}svg{display:block;width:100vw;height:100vh}</style>
<svg viewBox="0 0 400 400"><rect width="400" height="400" fill="#dfe9f2" data-part="sky"/>
<path d="M0 300Q200 250 400 300V400H0Z" fill="#fff" data-part="snow"/>
<path d="M120 120L170 190H230L280 120L290 230L200 320L110 230Z" fill="#d8642a" data-part="fox"/>
<path d="M150 235L200 320L250 235L200 260Z" fill="#fff"/>
<circle cx="165" cy="220" r="9"/><circle cx="235" cy="220" r="9"/></svg>"""


@dataclass
class _Logged(FakeImageProviders):
    home: Path = Path()

    def answer(self, request: httpx2.Request) -> httpx2.Response:
        credit, approved = (
            self.home / f"stand-in-openrouter-{name}" for name in ("credit", "approved")
        )
        self.credit = cast(Credit, credit.read_text().strip()) if credit.exists() else "paid"
        if approved.exists():
            code, challenge = approved.read_text().split()
            self.codes[code] = challenge
            approved.unlink()
        answered = super().answer(request)
        with (self.home / "stand-in-image-calls.log").open("a") as log:
            log.write(f"{self.asked[-1]} {answered.status_code}\n")
        return answered


def _offers(tools: list[Json], name: str) -> bool:
    return any(each.get("name") == name or _offers(each.get("tools") or [], name) for each in tools)


def _pictures(body: Json) -> tuple[Any, ...] | None:
    """A chat's picture: asked for, the call; answered, its outcome said."""
    if not body.get("tools") or is_side_call(body):
        return None
    items = conversation(body)
    asks = [
        at
        for at, item in enumerate(items)
        if item.get("role") == "user"
        and any(word in json.dumps(item.get("content")).lower() for word in ("picture", "carry on"))
    ]
    if not asks:
        return None
    turn, words = len(asks), json.dumps(items[asks[-1]].get("content")).lower()
    # What this ask's calls answered: GenerateImage first, then DrawPicture where Atlas draws.
    answers = [json.loads(item["output"]) for item in items[asks[-1] :] if "output" in item]
    if answers:
        first = answers[0].get("message", "")
        if len(answers) == 1 and "call DrawPicture" in first:
            page = {"html": FOX, "filename": "red-fox", "finish": True}
            return (ToolCall("DrawPicture", page, f"drawn-{turn}"),)
        tell = first.partition(TELL)[2]
        said = answers[-1].get("error", " ".join(each for each in (MADE, tell) if each))
        # A direct chat speaks its reply; a teammate's chat sends it.
        if not _offers(body["tools"], "SendToUser"):
            return (said,)
        return (ToolCall("SendToUser", {"content": said, "end_turn": True}, "said-picture"),)
    asked = {"description": "A red fox's head on snow under a blue sky.", "filename": "red-fox"}
    if "image model" in words:
        asked["made_by"] = "image_model"
    return (ToolCall("GenerateImage", asked, f"picture-{turn}"),)


def app_factory():
    home = paths.atlas_home().resolve()
    if home.name != "home" or home.parent.parent != Path(__file__).resolve().parents[3] / ".verify":
        raise ValueError("This fixture requires a disposable verify-atlas profile.")
    stand_in = _Logged(home=home)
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
