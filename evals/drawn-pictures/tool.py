"""A stdio MCP server that gives a model Atlas's own `DrawPicture`, run as the engine runs it, and
the skill's files, with two stand-ins: this machine's Chromium for the user's desktop app
(`render.mjs`) and the developer's Claude Code for the side look. `draw.py` starts one per picture
with what it needs in DRAWN_PICTURE (JSON) and ATLAS_HOME a throwaway profile."""

import asyncio
import base64
import fcntl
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
OUT = Path(_ASKED["out"])
SKILL = Path(_ASKED["skill"]) if _ASKED["skill"] else None
# At most this many pages drawn at once on this machine: without a graphics card a shader takes
# every core it is given.
_AT_ONCE = 4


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
    answer: Json = json.loads(done.stdout or '{"drawn": false, "errors": ["it died"]}')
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
        note(draw=self.drawn, **answer)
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
            },
        )


async def look(picture: Picture, question: str, *, rep_file: bool = False) -> str:
    shown = OUT / "look.png"
    shown.write_bytes(base64.b64decode(picture.data))
    said = await asyncio.to_thread(
        ask, _ASKED["model"], VISION_INSTRUCTIONS, [shown, question], effort="low", side=1400
    )
    note(look=said)
    return said


def _context() -> ToolContext:
    database = connect()
    now = time.time()
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="chat", model=_ASKED["model"], now=now)
    message = sessions.add_message(
        database, session, sessions.Message("user", _ASKED["words"]), now=now
    )
    # Begun an hour ahead, so its lease outlasts any picture: nothing here renews it.
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction=_ASKED["words"],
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
    kept = json.loads(said).get("file")
    if kept is not None:
        file = published_files.find(context.database, kept["id"])
        assert file is not None
        (OUT / "picture.png").write_bytes(published_files.whole(context.database, file))
        note(kept=file.name)
    return said


def _skill_file(args: Json) -> str:
    assert SKILL is not None
    wanted = (SKILL / str(args.get("file_path") or "SKILL.md")).resolve()
    note(read=str(args.get("file_path")))
    if wanted.is_file() and SKILL.resolve() in wanted.parents:
        return wanted.read_text()
    return "No such file."


def _tools() -> list[Json]:
    drawing = next(each for each in definitions("chat") if each["name"] == "DrawPicture")
    tools: list[Json] = [
        {
            "name": "DrawPicture",
            "description": drawing["description"],
            "inputSchema": drawing["parameters"],
        }
    ]
    if SKILL is not None:
        path = {"file_path": {"type": "string"}}
        tools.append(
            {
                "name": "Skill",
                "description": "Read a file of the drawing-pictures skill, such as "
                "references/scenes.md.",
                "inputSchema": {"type": "object", "properties": path, "required": ["file_path"]},
            }
        )
    return tools


async def main() -> None:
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
                name = asked["params"]["name"]
                said = _skill_file(args) if name == "Skill" else await _draw(args, context)
                answer = {"content": [{"type": "text", "text": said}]}
            case _:
                pass
        print(json.dumps({"jsonrpc": "2.0", "id": asked["id"], "result": answer}), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
