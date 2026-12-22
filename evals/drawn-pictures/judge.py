"""Judges two runs' pictures blind: each pair is shown twice, once in each order, by a model that
didn't draw them, and counts as a win only when both orders agree. Also makes the sheet to look at,
which decides what ships: a judge finds faults, people decide taste.

PYTHONPATH=. uv run python evals/drawn-pictures/judge.py <run> <run> [--judge claude-fable-5-2]
"""

import argparse
import json
import math
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from claude_cli import ask
from draw import HERE, RUNS, briefs
from PIL import Image, ImageDraw

type Json = dict[str, Any]
type Verdict = tuple[str, int, str]

_JUDGE = """\
Two people were each asked for the same picture. You are the one who asked, with a professional \
art director's eye. Choose the one you would use.
Weigh, in this order: does it plainly show what was asked, with the asked words right; is it well \
made (drawing, light, composition, type, nothing broken); is it a picture someone would remember \
rather than a stock one. More detail is not better in itself, and neither is less.
Answer with one line of JSON only: {"winner": "first" | "second" | "tie", "margin": 1 to 3, \
"why": "under 30 words, naming what decided it"}. "tie" only when you truly could not choose."""
_CELL = 380


def verdict(judge: str, words: str, first: str, second: str, label: str) -> Verdict:
    """Which run's picture the judge would use, by how much and why."""
    shown = [RUNS / run / label / "picture.png" for run in (first, second)]
    said = ask(judge, _JUDGE, [f"The request: {words}", "First:", shown[0], "Second:", shown[1]])
    found = re.search(r"\{.*\}", said, re.S)
    if found is None:
        raise ValueError(f"no verdict in {said[:200]!r}")
    answer: Json = json.loads(found.group())
    winner = {"first": first, "second": second}.get(answer["winner"], "tie")
    return winner, int(answer["margin"]), str(answer["why"])


def settled(verdicts: list[Verdict]) -> str:
    """The run both orders chose; a tie when they differ or either is one."""
    winners = {winner for winner, _, _ in verdicts}
    return winners.pop() if len(winners) == 1 else "tie"


def sign_test(wins: int, losses: int) -> float:
    """How likely a split at least this uneven is if neither run is better (two-sided)."""
    pairs, most = wins + losses, max(wins, losses)
    if pairs == 0:
        return 1.0
    tail = sum(math.comb(pairs, k) for k in range(most, pairs + 1))
    return min(1.0, 2 * tail / 2**pairs)


def sheet(runs: list[str], labels: list[str], out: Path) -> None:
    """One row a run, one column a brief."""
    page = Image.new("RGB", (_CELL * len(labels), (_CELL + 18) * len(runs)), "#777777")
    pen = ImageDraw.Draw(page)
    for row, run in enumerate(runs):
        for column, label in enumerate(labels):
            pen.text((column * _CELL + 4, row * (_CELL + 18) + 3), f"{run} {label}", fill="white")
            picture = Image.open(RUNS / run / label / "picture.png").convert("RGB")
            picture.thumbnail((_CELL - 6, _CELL - 6))
            page.paste(picture, (column * _CELL + 3, row * (_CELL + 18) + 18))
    page.save(out, quality=86)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("--judge", default="claude-fable-5-2")
    asked = parser.parse_args()
    before, after = asked.before, asked.after
    words = {label: f"{what} (shape {ratio})" for label, ratio, what in briefs("every")}
    labels = [
        label
        for label in words
        if all((RUNS / run / label / "picture.png").exists() for run in (before, after))
    ]
    orders = [(before, after), (after, before)]
    with ThreadPoolExecutor(16) as pool:
        going = {
            label: [
                pool.submit(verdict, asked.judge, words[label], first, second, label)
                for first, second in orders
            ]
            for label in labels
        }
        verdicts = {label: [each.result() for each in both] for label, both in going.items()}
    outcomes = {label: settled(both) for label, both in verdicts.items()}
    count = Counter(outcomes.values())
    for label in labels:
        print(f"{label:4} {outcomes[label]:16} {verdicts[label][0][2]}")
    result = {
        "before": before,
        "after": after,
        "judge": asked.judge,
        "pairs": len(labels),
        "wins": {name: count[name] for name in (before, after, "tie")},
        "sign_test_p": round(sign_test(count[after], count[before]), 3),
        "verdicts": verdicts,
        "drawing": {
            run: {
                label: json.loads((RUNS / run / label / "summary.json").read_text())
                for label in labels
            }
            for run in (before, after)
        },
    }
    named = f"{before}-against-{after}"
    (HERE / "results" / f"{named}.json").write_text(
        json.dumps(result, indent=1, ensure_ascii=False) + "\n"
    )
    sheet([before, after], labels, RUNS / f"{named}.jpg")
    print(json.dumps({key: result[key] for key in ("pairs", "wins", "sign_test_p")}))
    print(f"look at them: {RUNS / named}.jpg")


if __name__ == "__main__":
    main()
