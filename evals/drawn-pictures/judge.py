"""Judges two versions' pictures blind: each pair is shown twice, once in each order, by a model
that didn't draw them, and is a win only when both orders agree. Also makes the sheet to look at,
which decides what ships: a judge finds faults, people decide taste.

PYTHONPATH=. uv run python evals/drawn-pictures/judge.py <version> <version> [--set test]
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
from PIL import Image, ImageDraw
from suite import JUDGE, RUNS, cases, shape_asked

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


def pictures(version: str) -> dict[tuple[str, str], Path]:
    """The version's kept pictures, by case and number."""
    kept = sorted((RUNS / version / "pictures").glob("*/*/picture.png"))
    return {(each.parent.parent.name, each.parent.name): each for each in kept}


def verdict(judge: str, case: Json, first: Path, second: Path) -> Verdict:
    """Which of the two the judge would use, by how much and why."""
    request = f"The request: {case['ask']}{shape_asked(case)}"
    said = ask(judge, _JUDGE, [request, "First:", first, "Second:", second])
    found = re.search(r"\{.*\}", said, re.S)
    if found is None:
        raise ValueError(f"no verdict in {said[:200]!r}")
    answer: Json = json.loads(found.group())
    return str(answer["winner"]), int(answer["margin"]), str(answer["why"])


def settled(shown_first: str, shown_second: str) -> str:
    """`after`, `before` or `tie`, from one verdict with `before` shown first and one with it shown
    second. A win needs both; a tie is when they differ or either is one."""
    one = {"first": "before", "second": "after"}.get(shown_first, "tie")
    other = {"first": "after", "second": "before"}.get(shown_second, "tie")
    return one if one == other else "tie"


def sign_test(wins: int, losses: int) -> float:
    """How likely a split at least this uneven is if neither run is better (two-sided)."""
    pairs, most = wins + losses, max(wins, losses)
    if pairs == 0:
        return 1.0
    tail = sum(math.comb(pairs, k) for k in range(most, pairs + 1))
    return min(1.0, 2 * tail / 2**pairs)


def sheet(versions: list[str], shown: list[tuple[str, str]], out: Path) -> None:
    """One row a version, one column a picture."""
    page = Image.new("RGB", (_CELL * len(shown), (_CELL + 18) * len(versions)), "#777777")
    pen = ImageDraw.Draw(page)
    for row, version in enumerate(versions):
        for column, which in enumerate(shown):
            at = (column * _CELL + 4, row * (_CELL + 18) + 3)
            pen.text(at, f"{version} {which[0]}", fill="white")
            picture = Image.open(pictures(version)[which]).convert("RGB")
            picture.thumbnail((_CELL - 6, _CELL - 6))
            page.paste(picture, (column * _CELL + 3, row * (_CELL + 18) + 18))
    page.save(out, quality=86)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("--set", default="every", help="train, test, every, or names with commas")
    parser.add_argument("--judge", default=JUDGE)
    asked = parser.parse_args()
    chosen = cases(asked.set)
    before, after = pictures(asked.before), pictures(asked.after)
    shown = [which for which in before if which in after and which[0] in chosen]
    with ThreadPoolExecutor(16) as pool:
        going = {
            which: [
                pool.submit(verdict, asked.judge, chosen[which[0]], first[which], second[which])
                for first, second in ((before, after), (after, before))
            ]
            for which in shown
        }
        verdicts = {which: [each.result() for each in both] for which, both in going.items()}
    outcomes = {which: settled(both[0][0], both[1][0]) for which, both in verdicts.items()}
    count = Counter(outcomes.values())
    for which in shown:
        print(f"{'/'.join(which):22} {outcomes[which]:7} {verdicts[which][0][2]}")
    result = {
        "before": asked.before,
        "after": asked.after,
        "judge": asked.judge,
        "pairs": len(shown),
        "won": {name: count[name] for name in ("before", "after", "tie")},
        "sign_test_p": round(sign_test(count["after"], count["before"]), 3),
        "verdicts": {"/".join(which): both for which, both in verdicts.items()},
    }
    named = f"{asked.before}-against-{asked.after}-{asked.set}"
    (RUNS / f"{named}.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    sheet([asked.before, asked.after], shown, RUNS / f"{named}.jpg")
    print(json.dumps({key: result[key] for key in ("pairs", "won", "sign_test_p")}))
    print(f"look at them: {RUNS / named}.jpg")


if __name__ == "__main__":
    main()
