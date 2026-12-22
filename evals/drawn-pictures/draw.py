"""Draws every brief with a Claude model as a Make chat would, through Atlas's own DrawPicture.

PYTHONPATH=. uv run python evals/drawn-pictures/draw.py <name> --model claude-opus-5-6 \\
    [--effort high] [--briefs practice|held|p3,h1] [--skill <folder> | --no-skill] [--at-once 6]
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from claude_cli import clean_environment

type Json = dict[str, Any]
type Brief = tuple[str, str, str]

HERE = Path(__file__).parent
REPO = HERE.parent.parent
RUNS = REPO / ".evals" / "drawn-pictures"
_ATLAS = (
    "You are Atlas, an assistant working for one user in a desktop app. The user asked for "
    "something on the app's Make page. They see only the finished picture and your one-line reply "
    "at the end. Nobody can answer questions; decide and make it. No image model is set up, so "
    "you draw pictures in code with DrawPicture."
)
_LOADED = (
    "You have loaded the drawing-pictures skill; follow it. Read its reference files with Skill."
)


def briefs(asked: str) -> list[Brief]:
    every: dict[str, list[Brief]] = json.loads((HERE / "briefs.json").read_text())
    known = [(e[0], e[1], e[2]) for group in every.values() for e in group]
    if asked == "every":
        return known
    named = [e[0] for e in every[asked]] if asked in every else asked.split(",")
    return [brief for brief in known if brief[0] in named]


def one(brief: Brief, name: str, model: str, effort: str, skill: Path | None) -> str:
    """Draws `brief` and says how it went; a picture already there is kept."""
    label, ratio, words = brief
    out = RUNS / name / label
    if (out / "picture.png").exists():
        return f"{label} already drawn"
    out.mkdir(parents=True, exist_ok=True)
    # As Make words the ask (desktop/src/renderer/app/make/kinds.ts, askOf).
    asked = f"Make a picture: {words}" + ("" if ratio == "1:1" else f" Aspect ratio {ratio}.")
    system = _ATLAS
    if skill is not None:
        system += f"\n\n{_LOADED}\n\n{(skill / 'SKILL.md').read_text()}"
    picture = {"out": str(out), "model": model, "words": asked, "skill": str(skill or "")}
    server: Json = {
        "command": sys.executable,
        "args": [str(HERE / "tool.py")],
        "env": {
            **{key: os.environ[key] for key in ("PATH", "HOME", "CHROMIUM") if key in os.environ},
            "PYTHONPATH": f"{REPO}:{HERE}",
            "ATLAS_HOME": str(out / "home"),
            "DRAWN_PICTURE": json.dumps(picture),
        },
    }
    began = time.monotonic()
    done = subprocess.run(
        [
            *(
                "claude",
                "-p",
                asked,
                "--model",
                model,
                "--effort",
                effort,
                "--system-prompt",
                system,
            ),
            *("--setting-sources", "", "--strict-mcp-config", "--no-session-persistence"),
            *("--mcp-config", json.dumps({"mcpServers": {"atlas": server}}), "--tools", ""),
            *("--allowedTools", "mcp__atlas__DrawPicture,mcp__atlas__Skill"),
            *("--output-format", "json"),
        ],
        capture_output=True,
        text=True,
        env=clean_environment() | {"MCP_TOOL_TIMEOUT": "600000", "MCP_TIMEOUT": "120000"},
        cwd=tempfile.gettempdir(),
        timeout=1800,
        check=False,
    )
    seconds = round(time.monotonic() - began)
    try:
        ended: Json = json.loads(done.stdout)
    except ValueError:
        ended = {"result": (done.stdout + done.stderr)[-500:]}
    usage: Json = ended.get("usage") or {}
    kept = (out / "picture.png").exists()
    summary = {
        "kept": kept,
        "seconds": seconds,
        "usd": ended.get("total_cost_usd"),
        "output_tokens": usage.get("output_tokens"),
        "reply": ended.get("result"),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False) + "\n")
    return f"{label} {'drawn' if kept else 'NO PICTURE'} in {seconds} s"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--model", required=True)
    # What a chat on the user's Claude plan runs at.
    parser.add_argument("--effort", default="high")
    parser.add_argument("--briefs", default="practice")
    parser.add_argument("--skill", type=Path, default=REPO / "skills" / "drawing-pictures")
    parser.add_argument("--no-skill", action="store_true")
    parser.add_argument("--at-once", type=int, default=6)
    asked = parser.parse_args()
    skill = None if asked.no_skill else asked.skill.resolve()
    failed = 0
    with ThreadPoolExecutor(asked.at_once) as pool:
        going = [
            pool.submit(one, brief, asked.name, asked.model, asked.effort, skill)
            for brief in briefs(asked.briefs)
        ]
        for each in as_completed(going):
            said = each.result()
            failed += "NO PICTURE" in said
            print(said, flush=True)
    print(f"{len(going) - failed} of {len(going)} drawn")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
