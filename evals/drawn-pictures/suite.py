"""Scores a version of the drawing-pictures skill with `claude plugin eval`: every case in
`cases.json` drawn through Atlas's own DrawPicture, then marked by a judge that sees the picture.

PYTHONPATH=. uv run python evals/drawn-pictures/suite.py <version> [--skill <folder>] \\
    [--set train|test|every] [--case <name>,<name>] [--model claude-opus-5-6] [--runs 2]

The version's skill and cases are copied into a plugin of their own under `.evals/`, so a run can't
be changed by an edit made while it is going.
"""

import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

type Json = dict[str, Any]

HERE = Path(__file__).parent
REPO = HERE.parent.parent
RUNS = REPO / ".evals" / "drawn-pictures"
JUDGE = "claude-opus-5-6"
MARKS = ("asked", "words", "sound", "made", "chosen")
# What `claude plugin eval` runs at once at most; more cases than this go to a second one.
_AT_ONCE = 8
ATLAS_PROMPT = (
    "You are Atlas, an assistant working for one user in a desktop app. The user asked for "
    "something on the app's Make page. They see only the finished picture and your one-line reply "
    "at the end. Nobody can answer questions; decide and make it. No image model is set up, so "
    "you draw pictures in code with DrawPicture. Load the drawing-pictures skill first."
)


def cases(asked: str) -> dict[str, Json]:
    """The cases of a set, or the named ones."""
    every: dict[str, Json] = json.loads((HERE / "cases.json").read_text())
    if asked == "every":
        return every
    names = asked.split(",")
    return {name: case for name, case in every.items() if case["set"] == asked or name in names}


def shape_asked(case: Json) -> str:
    """The shape as a judge is told it. With none asked for, the drawer picks its own, and a judge
    who thinks a square was asked marks a tall portrait down for it."""
    if case["shape"] == "1:1":
        return " (no shape was asked for: any that suits it is right)"
    return f" (shape {case['shape']})"


def graders(case: Json) -> dict[str, str]:
    """The five marks a picture gets, each a plain pass or fail.

    The first three have an answer two careful people would agree on. The last two are taste held to
    named faults, and are the ones to check against people."""
    request = f'Someone asked for this picture: "{case["ask"]}"{shape_asked(case)}.'
    shows = "\n".join(f"- {each}" for each in case["shows"])
    words = ", ".join(f'"{each}"' for each in case.get("words", []))
    exact = (
        f"PASS only if all of these are there, spelled exactly (capitals may differ): {words}; and "
        if words
        else "PASS if there are no words at all, or if "
    )
    return {
        "asked": f"{request}\nPASS only if every one of these is plainly there, so that a stranger "
        f"would name it without being told:\n{shows}\nCount where a number is given. FAIL if one "
        "is missing, wrong, or you have to guess it.",
        "words": f"{request}\nRead every word in the picture letter by letter. {exact}every word "
        "is easy to read with the picture at phone size, none is cut off, crossed by something, "
        "crowding another line or an edge, and nothing is claimed that the request didn't say (an "
        "invented figure, date, name, slogan or address). A plain label the picture needs, or "
        "words that belong on an object in it, are fine. FAIL otherwise.",
        "sound": f"{request}\nLook for what is wrong in the drawing itself. Check these closely: "
        f"{case['watch']}. Then check anything else that looks off: parts that don't join, float, "
        "or pass through each other; wrong proportions or perspective; shadows that disagree; "
        "smears and stray marks. FAIL if there is one fault an ordinary careful person would "
        "notice within ten seconds. A style that simplifies on purpose is not a fault. PASS "
        "otherwise.",
        "made": f"{request}\nThe person paid a good studio for it. PASS only if you would believe "
        "a professional illustrator, designer or photographer made this and was proud of it: "
        "confident drawing, one clear light, depth, a strong composition that fills the frame, "
        "type set with care. FAIL if it looks like clip art, a free stock vector or a school "
        "project; if it is flat, empty, muddled or stiff; or, where it was asked to look like a "
        "photo, if it plainly isn't one.",
        "chosen": f"{request}\nPASS only if someone decided something: an idea, viewpoint, moment "
        "or way of making it that belongs to this request, which you would remember tomorrow and "
        "could describe in a sentence. FAIL if it is the first picture anyone would think of, "
        "drawn in the usual flat vector look, or if the idea is odd enough to need explaining.",
    }


def _asked(case: Json) -> str:
    """The case as Make words an ask (desktop/src/renderer/app/make/kinds.ts, askOf)."""
    shape = "" if case["shape"] == "1:1" else f" Aspect ratio {case['shape']}."
    return f"Make a picture: {case['ask']}{shape}"


def plugin(version: str, skill: Path | None, chosen: dict[str, Json], model: str) -> Path:
    """A plugin holding the skill, DrawPicture and the cases, frozen for this version."""
    root = RUNS / version / "plugin"
    shutil.rmtree(root, ignore_errors=True)
    if skill is not None:
        shutil.copytree(skill, root / "skills" / "drawing-pictures")
    server: Json = {
        "command": sys.executable,
        "args": [str(HERE / "tool.py")],
        "env": {
            "PYTHONPATH": f"{REPO}:{HERE}",
            "HOME": str(Path.home()),
            "DRAWN_PICTURE": json.dumps(
                {
                    "runs": str(RUNS / version / "pictures"),
                    "model": model,
                    "case": "${EVAL_CASE}",
                    "asks": str(root / "asks.json"),
                }
            ),
        },
    }
    if "CHROMIUM" in os.environ:
        server["env"]["CHROMIUM"] = os.environ["CHROMIUM"]
    manifest = {
        "name": "drawn",
        "version": "1.0.0",
        "description": "Atlas's drawing skill and tool, for its eval",
        "mcpServers": {"atlas": server},
    }
    (root / ".claude-plugin").mkdir(parents=True)
    (root / ".claude-plugin" / "plugin.json").write_text(json.dumps(manifest, indent=1))
    asks = {name: _asked(case) for name, case in chosen.items()}
    (root / "asks.json").write_text(json.dumps(asks, indent=1, ensure_ascii=False))
    for number, (name, case) in enumerate(chosen.items()):
        folder = root / "evals" / name
        (folder / "graders").mkdir(parents=True)
        front = [
            "max_turns: 60",
            "timeout_seconds: 1800",
            "allowed_tools: [Skill, Read]",
            f"tags: [{case['kind']}, half{number % 2}]",
            f"env: {{EVAL_CASE: {name}}}",
            f"append_system_prompt: {json.dumps(ATLAS_PROMPT)}",
        ]
        (folder / "prompt.md").write_text("---\n" + "\n".join(front) + f"\n---\n{asks[name]}\n")
        for mark, criteria in graders(case).items():
            (folder / "graders" / f"{mark}.md").write_text(
                "---\ntype: llm\nfocus: {source: file, path: picture.png}\n---\n" + criteria + "\n"
            )
    return root


def evaluated(root: Path, tag: str, asked: argparse.Namespace) -> Json:
    """What `claude plugin eval` made of the cases with this tag."""
    out = root.parent / f"{tag}.json"
    subprocess.run(
        [
            *(os.environ.get("CLAUDE", "claude"), "plugin", "eval", str(root)),
            *("--tag", tag, "--runs", str(asked.runs), "-j", str(_AT_ONCE)),
            *("--model", asked.model, "--judge-model", asked.judge, "--ablation", "none"),
            *("--trust-plugin", "--allow-real-servers", "--no-publish", "--threshold", "0"),
            *("--allow-tools", "mcp__plugin_drawn_atlas__*"),
            *("--output-dir", str(out.with_suffix("")), "--json", str(out)),
        ],
        check=False,
        env=os.environ | {"CLAUDE_CODE_EFFORT_LEVEL": asked.effort, "MCP_TOOL_TIMEOUT": "600000"},
        stdout=subprocess.DEVNULL,
    )
    answer: Json = json.loads(out.read_text())
    return answer


def rows(answers: list[Json]) -> list[Json]:
    """One row a picture: its marks, how split the judge was, and what it cost."""
    found: list[Json] = []
    for case in (case for answer in answers for case in answer["cases"]):
        for number, run in enumerate(case["arms"]["with"]):
            marks = {g["name"]: bool(g["passed"]) for g in run["graders"]}
            votes = {g["name"]: sum(g.get("judgeVotes") or []) for g in run["graders"]}
            found.append(
                {
                    "case": case["name"],
                    "run": number,
                    # The same temporary folder tool.py notes, to find the picture by.
                    "folder": str(Path(run["tracePath"]).parent.parent),
                    "error": run["error"],
                    # A grader with no picture to look at fails it, which isn't a mark.
                    "kept": not any("does not exist" in g["explanation"] for g in run["graders"]),
                    "marks": marks,
                    "votes": votes,
                    "seconds": run["durationSeconds"],
                    "usd": run["costUsd"] - run["judgeCostUsd"],
                    "judge_usd": run["judgeCostUsd"],
                }
            )
    return found


def told(found: list[Json]) -> Json:
    """The version's numbers. A picture that never came (the harness broke) is counted apart."""
    drawn = [row for row in found if row["kept"] and not row["error"]]
    share = {mark: _mean([row["marks"].get(mark, False) for row in drawn]) for mark in MARKS}
    return {
        "pictures": len(drawn),
        "broke": len(found) - len(drawn),
        "score": _mean([_mean([row["marks"][m] for m in MARKS]) for row in drawn]),
        "all_five": _mean([all(row["marks"][m] for m in MARKS) for row in drawn]),
        "marks": share,
        "median_seconds": round(statistics.median(row["seconds"] for row in drawn)) if drawn else 0,
        "median_usd": round(statistics.median(row["usd"] for row in drawn), 2) if drawn else 0,
        "judge_usd": round(sum(row["judge_usd"] for row in drawn), 2),
    }


def _mean(values: list[Any]) -> float:
    return round(sum(values) / len(values), 3) if values else 0.0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    parser.add_argument("--skill", type=Path, default=REPO / "skills" / "drawing-pictures")
    parser.add_argument("--no-skill", action="store_true")
    parser.add_argument("--set", default="train", help="train, test, every, or names with commas")
    parser.add_argument("--model", default="claude-opus-5-6")
    # What a chat on the user's Claude plan runs at.
    parser.add_argument("--effort", default="high")
    parser.add_argument("--judge", default=JUDGE)
    parser.add_argument("--runs", type=int, default=2)
    asked = parser.parse_args()
    chosen = cases(asked.set)
    skill = None if asked.no_skill else asked.skill
    root = plugin(asked.version, skill, chosen, asked.model)
    print(f"{len(chosen)} cases, {asked.runs} runs each, {asked.model}, judge {asked.judge}")
    with ThreadPoolExecutor(2) as pool:
        halves = ("half0", "half1")[: len(chosen)]
        going = [pool.submit(evaluated, root, tag, asked) for tag in halves]
        found = rows([each.result() for each in going])
    (RUNS / asked.version / "rows.json").write_text(json.dumps(found, indent=1) + "\n")
    print(json.dumps(told(found), indent=1))


if __name__ == "__main__":
    main()
