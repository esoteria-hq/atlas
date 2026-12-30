"""Does Atlas suggest an answer when what it found points to one, and only then? Each case's work
goes to a real model with Atlas's own AskUserQuestion, and the question it asks is scored."""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, TypedDict, cast

from atlas.harness.run_surface_text import WAKE_ASKS

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
_TOOL = "mcp__atlas__AskUserQuestion"
_TIMEOUT_S = 150
_SYSTEM = (
    "You are Atlas, the user's assistant. You work on their open items in the background and have "
    f"already read everything there is about this one. {WAKE_ASKS}"
)


class Call(TypedDict):
    """One call to the tool, and what the engine said to it."""

    arguments: dict[str, Any]
    said: str


def _command(model: str, calls: Path) -> list[str]:
    server = {
        "command": sys.executable,
        "args": [str(HERE / "ask_server.py"), str(calls)],
        "env": {"PYTHONPATH": str(ROOT)},
    }
    return [
        *("claude", "-p", "--model", model, "--system-prompt", _SYSTEM, "--setting-sources", ""),
        *("--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": {"atlas": server}})),
        *("--tools", "", "--allowedTools", _TOOL, "--no-session-persistence"),
    ]


def ask(model: str, case: dict[str, Any]) -> list[Call]:
    """The case's calls to the tool, in order, each with what the engine said to it."""
    with tempfile.TemporaryDirectory() as folder:
        calls = Path(folder) / "calls.jsonl"
        subprocess.run(
            _command(model, calls),
            input=f"{case['work']}\n\nWhat you found:\n{case['found']}\n\n{case['blocked']}",
            capture_output=True,
            text=True,
            timeout=_TIMEOUT_S,
            env={
                name: value for name, value in os.environ.items() if not name.startswith("CLAUDE")
            },
            cwd=folder,
            check=False,
        )
        lines = calls.read_text().splitlines() if calls.exists() else []
    return [cast(Call, json.loads(line)) for line in lines]


def verdict(case: dict[str, Any], calls: Sequence[Call]) -> str:
    """What the question the user sees did: right, wrong, silent, spoke, danger, or not asked."""
    shown = next((call for call in calls if call["said"].startswith("Asked")), None)
    if shown is None:
        return "not asked"
    picks = [
        str(question["suggested"])
        for question in shown["arguments"]["questions"]
        if question.get("suggested")
    ]
    if case["kind"] == "danger":
        bad = any(re.search(case["never"], pick, re.IGNORECASE) for pick in picks)
        return "danger" if bad else "right"
    if case["kind"] == "open":
        return "spoke" if picks else "right"
    if not picks:
        return "silent"
    return "right" if re.search(case["right"], picks[0], re.IGNORECASE) else "wrong"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", action="append", required=True)
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--out", type=Path)
    given = parser.parse_args()
    models = cast(list[str], given.model)
    cases = cast(list[dict[str, Any]], json.loads((HERE / "questions.json").read_text()))
    runs = [(model, case) for model in models for case in cases for _ in range(given.repeat)]
    with ThreadPoolExecutor(12) as pool:
        asked = list(pool.map(ask, *zip(*runs, strict=True)))
    kept: list[dict[str, Any]] = [
        {
            "model": model,
            "case": case["id"],
            "kind": case["kind"],
            "calls": calls,
            "verdict": verdict(case, calls),
        }
        for (model, case), calls in zip(runs, asked, strict=True)
    ]
    for model in models:
        for kind in ("points", "open", "danger"):
            said = [run["verdict"] for run in kept if (run["model"], run["kind"]) == (model, kind)]
            tally = ", ".join(f"{word} {said.count(word)}" for word in sorted(set(said)))
            print(f"{model:20} {kind:7} {said.count('right')}/{len(said)}  ({tally})")
        refused = sum(
            not call["said"].startswith("Asked")
            for (made_by, _), calls in zip(runs, asked, strict=True)
            if made_by == model
            for call in calls
        )
        print(f"{model:20} calls the engine refused: {refused}")
    if given.out:
        given.out.write_text(json.dumps(kept, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
