"""Does a comment on part of a picture change that part and nothing else? Draws each picture, sends
the comments a user would pin on it as Atlas's own chat words them, and measures what moved.

PYTHONPATH=. uv run python evals/drawn-pictures/change.py <name> [--case boy,logo] [--runs 1]
"""

import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from claude_cli import clean_environment
from suite import ATLAS_PROMPT, REPO, RUNS

from atlas.tools.picture_changes import Parts, moved

type Json = dict[str, Any]

HERE = Path(__file__).parent
SKILL = REPO / "skills" / "drawing-pictures"
# What is asked, then each comment as (words its part's name holds, what to change there).
CASES: dict[str, tuple[str, str, list[tuple[tuple[str, ...], str]]]] = {
    "boy": (
        "a 10 year old boy playing in a field, blue t-shirt",
        "4:3",
        [(("shirt",), "red"), (("field", "grass", "meadow"), "purple")],
    ),
    "invitation": (
        "an invitation to our summer party, Friday 12 June, 6pm, the Boat House",
        "3:4",
        [(("date", "friday", "june", "when"), "it's Saturday 13 June now")],
    ),
    "robot": (
        "a small robot watering a plant, for our about page",
        "1:1",
        [(("plant", "flower"), "make it a cactus")],
    ),
    "candle": (
        "product shot of a candle in a green glass jar, label says Morrow, dark background",
        "1:1",
        [(("jar", "glass"), "blue glass, not green")],
    ),
}


def _claude(ask: str, model: str, effort: str, server: Json) -> Json:
    skill = (SKILL / "SKILL.md").read_text()
    system = f"{ATLAS_PROMPT}\n\nThe skill, loaded:\n\n{skill}"
    began = time.monotonic()
    done = subprocess.run(
        [
            *(os.environ.get("CLAUDE", "claude"), "-p", ask, "--model", model, "--effort", effort),
            *("--system-prompt", system, "--setting-sources", "", "--strict-mcp-config"),
            *("--mcp-config", json.dumps({"mcpServers": {"atlas": server}}), "--tools", "Read"),
            *("--allowedTools", f"mcp__atlas__DrawPicture,Read({SKILL}/**)"),
            *("--add-dir", str(SKILL), "--no-session-persistence", "--output-format", "json"),
        ],
        capture_output=True,
        text=True,
        env=clean_environment() | {"MCP_TOOL_TIMEOUT": "600000"},
        cwd=tempfile.gettempdir(),
        timeout=1800,
        check=False,
    )
    ended: Json = json.loads(done.stdout)
    return {
        "seconds": round(time.monotonic() - began),
        "usd": round(ended.get("total_cost_usd") or 0, 2),
        "reply": ended.get("result"),
    }


def _server(out: Path, name: str, model: str, home: Path | None) -> Json:
    asks = out / "asks.json"
    asked = {"runs": str(out), "model": model, "case": name, "asks": str(asks)}
    environment = {
        key: os.environ[key] for key in ("PATH", "HOME", "CHROMIUM") if key in os.environ
    }
    return {
        "command": sys.executable,
        "args": [str(HERE / "tool.py")],
        "env": environment
        | {
            "PYTHONPATH": f"{REPO}:{HERE}",
            "DRAWN_PICTURE": json.dumps(asked | ({"home": str(home)} if home else {})),
        },
    }


def _steps(folder: Path) -> list[Json]:
    return [json.loads(line) for line in (folder / "steps.jsonl").read_text().splitlines()]


def _commented(home: Path, picture: str, comments: list[tuple[tuple[str, ...], str]]) -> Json:
    """The words the chat sends the model for comments pinned on the picture's own parts, worked
    out by the engine in the profile that holds it."""
    code = (HERE / "commented.py").read_text()
    done = subprocess.run(
        [sys.executable, "-c", code, picture, json.dumps(comments)],
        capture_output=True,
        text=True,
        env=os.environ | {"ATLAS_HOME": str(home), "PYTHONPATH": str(REPO)},
        check=False,
    )
    if done.returncode:
        raise RuntimeError(done.stderr[-600:])
    answer: Json = json.loads(done.stdout)
    return answer


def one(name: str, version: str, number: int, model: str, effort: str) -> Json:
    ask, shape, comments = CASES[name]
    out = RUNS / version / f"{name}-{number}"
    out.mkdir(parents=True)
    words = f"Make a picture: {ask} Aspect ratio {shape}."
    (out / "asks.json").write_text(json.dumps({"first": words, "change": words}))
    made = _claude(words, model, effort, _server(out, "first", model, None))
    first = out / "first" / "0"
    kept = next(step for step in _steps(first) if "kept" in step)
    said = _commented(first / "home", kept["id"], comments)
    changed = _claude(said["words"], model, effort, _server(out, "change", model, first / "home"))
    steps = _steps(out / "change" / "0")
    measured = [step["changed"]["percent_of_each_part"] for step in steps if "changed" in step]
    asked_for = [each["part"] for each in said["pinned"]]
    after = _measured(out, said["parts"])
    return {
        "case": name,
        "parts": said["parts"]["names"],
        "asked": asked_for,
        "moved": {part: after.get(part, 0) for part in asked_for},
        "others": {part: share for part, share in after.items() if part not in asked_for},
        "told": measured,
        "first": made,
        "change": changed,
    }


def _measured(out: Path, parts: Json) -> dict[str, int]:
    """What moved between the two kept pictures, on the first one's parts."""
    before, after = (
        (out / turn / "0" / "picture.png").read_bytes() for turn in ("first", "change")
    )
    on = Parts(parts["names"], parts["columns"], parts["rows"], parts["runs"])
    return moved(before, base64.b64encode(after).decode(), on).percent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    parser.add_argument("--case", default=",".join(CASES))
    parser.add_argument("--model", default="claude-opus-5-6")
    parser.add_argument("--effort", default="high")
    parser.add_argument("--runs", type=int, default=1)
    asked = parser.parse_args()
    with ThreadPoolExecutor(6) as pool:
        going = [
            pool.submit(one, name, asked.version, number, asked.model, asked.effort)
            for name in asked.case.split(",")
            for number in range(asked.runs)
        ]
        rows = [each.result() for each in going]
    (RUNS / asked.version / "changes.json").write_text(json.dumps(rows, indent=1) + "\n")
    for row in rows:
        print(json.dumps({key: row[key] for key in ("case", "asked", "moved", "others")}))
        print("   change:", row["change"]["seconds"], "s, first:", row["first"]["seconds"], "s")


if __name__ == "__main__":
    main()
