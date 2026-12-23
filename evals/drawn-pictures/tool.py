"""The eval plugin's MCP server: Atlas's own `DrawPicture`, run as the engine runs it, with two
stand-ins: this machine's Chromium for the user's desktop app (`render.mjs`) and the developer's
Claude Code for the side look. `claude plugin eval` starts one a picture, in that run's folder,
where the kept picture goes for the judge; everything else is kept beside the version's others."""

import asyncio
import base64
import fcntl
import io
import json
import os
import subprocess
import sys
import time
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

from claude_cli import ask
from PIL import Image

from atlas.devices.devices import Answered
from atlas.harness.vision import VISION_INSTRUCTIONS
from atlas.memory.store import MemoryStore
from atlas.pictures import Picture
from atlas.store import published_files, sessions, tasks
from atlas.store.db import connect
from atlas.tools import draw_picture
from atlas.tools.registry import definitions
from atlas.tools.services import DeviceLine
from atlas.tools.tool_context import RunContext, ServiceContext, ToolContext

type Json = dict[str, Any]

HERE = Path(__file__).parent
_ASKED: Json = json.loads(os.environ["DRAWN_PICTURE"])


_ASK: str = json.loads(Path(_ASKED["asks"]).read_text())[_ASKED["case"]]


def _own_folder() -> Path:
    """The next free numbered folder for this case: its runs may start at once."""
    case = Path(_ASKED["runs"]) / _ASKED["case"]
    case.mkdir(parents=True, exist_ok=True)
    for number in range(1000):
        try:
            (case / str(number)).mkdir()
        except FileExistsError:
            continue
        return case / str(number)
    raise RuntimeError(f"{case} is full")


OUT = _own_folder()
# At most this many pages drawn at once on this machine: without a graphics card a shader takes
# every core it is given.
_AT_ONCE = 4
_SEEN = 1400


def note(**what: object) -> None:
    with (OUT / "steps.jsonl").open("a") as steps:
        steps.write(json.dumps(what, ensure_ascii=False) + "\n")


@contextmanager
def _a_turn() -> Generator[None]:
    while True:
        for turn in range(_AT_ONCE):
            with (HERE / f".turn{turn}").open("w") as held:
                try:
                    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    continue
                yield
                return
        time.sleep(0.5)


def _drawn(page: Path, picture: Path, size: list[str]) -> Json:
    """What `render.mjs` says of drawing `page` into `picture`."""
    began = time.monotonic()
    with _a_turn():
        done = subprocess.run(
            ["node", str(HERE / "render.mjs"), str(page), str(picture), *size],
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
    if not done.stdout:
        # The harness's fault, never the model's: without this the model redraws for nothing.
        note(broke=done.stderr[-600:])
        raise RuntimeError(f"the stand-in browser didn't start: {done.stderr[-300:]}")
    answer: Json = json.loads(done.stdout)
    return {**answer, "seconds": round(time.monotonic() - began, 1)}


class StandInDesktop:
    """The device line with one desktop app on it, which draws with this machine's Chromium."""

    drawn = 0

    async def ask_any_desktop(
        self, method: str, params: Json, *, within_s: float, stopped: asyncio.Event | None = None
    ) -> Answered:
        assert method == "picture.render"
        self.drawn += 1
        page, picture = OUT / f"{self.drawn}.html", OUT / f"{self.drawn}.png"
        page.write_text(params["html"])
        size = [str(params["width"]), str(params["height"])]
        answer = await asyncio.to_thread(_drawn, page, picture, size)
        note(draw=self.drawn, **{k: v for k, v in answer.items() if k != "parts"})
        data = base64.b64encode(picture.read_bytes()).decode() if picture.exists() else ""
        return Answered(
            "stand-in",
            "Stand-in",
            {
                "media_type": "image/png",
                "data": data,
                "errors": [f"Uncaught {each}" for each in answer["errors"]]
                if not answer["drawn"]
                else answer["errors"],
                "cut_off": answer.get("cut_off", []),
                "unfinished": False,
                "parts": answer.get("parts"),
                "words": answer.get("words", []),
            },
        )


async def look(picture: Picture, question: str, *, rep_file: bool = False) -> str:
    # Several may look at once, each at a piece of the picture.
    shown = OUT / f"look-{uuid.uuid4().hex[:8]}.png"
    shown.write_bytes(base64.b64decode(picture.data))
    said = await asyncio.to_thread(
        ask, _ASKED["model"], VISION_INSTRUCTIONS, [shown, question], effort="low", side=_SEEN
    )
    note(look=said)
    return said


def _context() -> ToolContext:
    database = connect()
    now = time.time()
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="chat", model=_ASKED["model"], now=now)
    message = sessions.add_message(database, session, sessions.Message("user", _ASK), now=now)
    # Begun an hour ahead, so its lease outlasts any picture: nothing here renews it.
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction=_ASK,
        trigger="chat",
        toolset="chat",
        owner="eval",
        now=now + 3600,
    )
    return ToolContext(
        session,
        MemoryStore(),
        database,
        services=ServiceContext(devices=cast(DeviceLine, StandInDesktop()), look_at=look),
        run_state=RunContext(task=task, trigger="chat"),
    )


async def _draw(args: Json, context: ToolContext) -> str:
    said = await draw_picture.draw(args, context)
    if changed := json.loads(said).get("changed"):
        note(changed=changed)
    kept = json.loads(said).get("file")
    if kept is not None:
        file = published_files.find(context.database, kept["id"])
        assert file is not None
        whole = published_files.whole(context.database, file)
        (OUT / "picture.png").write_bytes(whole)
        # The judge sees it about as large as a person does on a screen.
        seen = Image.open(io.BytesIO(whole)).convert("RGB")
        seen.thumbnail((_SEEN, _SEEN))
        seen.save("picture.png")
        note(kept=file.name, id=file.id)
    return said


def _tools() -> list[Json]:
    drawing = next(each for each in definitions("chat") if each["name"] == "DrawPicture")
    return [
        {
            "name": "DrawPicture",
            "description": drawing["description"],
            "inputSchema": drawing["parameters"],
        }
    ]


async def main() -> None:
    # A change works on a picture an earlier run kept, so it takes that run's profile.
    os.environ["ATLAS_HOME"] = str(_ASKED.get("home") or OUT / "home")
    # Which of the eval's runs this is: its trace sits in the same temporary folder.
    note(began=time.time(), folder=str(Path.cwd()))
    context = _context()
    for line in sys.stdin:
        asked: Json = json.loads(line)
        if "id" not in asked:
            continue
        answer: Json = {}
        match asked["method"]:
            case "initialize":
                answer = {
                    "protocolVersion": asked["params"]["protocolVersion"],
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "atlas", "version": "1"},
                }
            case "tools/list":
                answer = {"tools": _tools()}
            case "tools/call":
                args: Json = asked["params"].get("arguments") or {}
                answer = {"content": [{"type": "text", "text": await _draw(args, context)}]}
            case _:
                pass
        print(json.dumps({"jsonrpc": "2.0", "id": asked["id"], "result": answer}), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
