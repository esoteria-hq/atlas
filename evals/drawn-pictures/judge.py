"""Judges two versions' pictures blind, one quality at a time (`qualities.py`, `eyes.py`): how much
better each looks, with the request left out, then how well each answers the request. Prints which
qualities one version is behind on, which is what to work on next, and makes a sheet to look at.

PYTHONPATH=. uv run python evals/drawn-pictures/judge.py <version> <version> [--set test]
"""

import argparse
import json
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import eyes
from PIL import Image, ImageDraw
from qualities import BRIEF, LOOKS
from suite import JUDGE, RUNS, cases, shape_asked

type Json = dict[str, Any]

# The share of people who would pick a picture, as judged, within which nobody is ahead. Two orders
# of one pair differ by about this much.
_LEVEL = 0.05
_CELL = 380


def pictures(version: str) -> dict[tuple[str, str], Path]:
    """The version's kept pictures, by case and number."""
    kept = sorted((RUNS / version / "pictures").glob("*/*/picture.png"))
    return {(each.parent.parent.name, each.parent.name): each for each in kept}


def winner(share: float) -> str:
    """`before`, `after` or `tie`, from the share of people who would pick the first."""
    if abs(share - 0.5) <= _LEVEL:
        return "tie"
    return "before" if share > 0.5 else "after"


def sign_test(wins: int, losses: int) -> float:
    """How likely a split at least this uneven is if neither run is better (two-sided)."""
    pairs, most = wins + losses, max(wins, losses)
    if pairs == 0:
        return 1.0
    tail = sum(math.comb(pairs, k) for k in range(most, pairs + 1))
    return min(1.0, 2 * tail / 2**pairs)


def means(found: list[Json], name: str) -> list[float] | None:
    """What both versions average on a quality, over the pictures it applies to."""
    given = [one["scores"][name] for one in found if one["scores"].get(name)]
    return (
        [round(sum(side) / len(given), 1) for side in zip(*given, strict=True)] if given else None
    )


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
    parser.add_argument("--at-once", type=int, default=12)
    asked = parser.parse_args()
    chosen = cases(asked.set)
    before, after = pictures(asked.before), pictures(asked.after)
    shown = [which for which in before if which in after and which[0] in chosen]

    def judged(which: tuple[str, str]) -> Json:
        case = chosen[which[0]]
        looks = eyes.looks(asked.judge, before[which], after[which])
        request = f"{case['ask']}{shape_asked(case)}"
        answers = eyes.brief(asked.judge, request, before[which], after[which])
        return looks | {"scores": looks["scores"] | answers["scores"], "brief": answers["said"]}

    with ThreadPoolExecutor(asked.at_once) as pool:
        found = dict(zip(shown, pool.map(judged, shown), strict=True))
    won = [winner(one["share"]) for one in found.values()]
    for which, one in found.items():
        print(f"{'/'.join(which):22} {100 * (1 - one['share']):3.0f} of 100 pick {asked.after}")
    for name in (*LOOKS, *BRIEF):
        if (both := means(list(found.values()), name)) is not None:
            print(f"{name:12} {both[0]:4} {both[1]:4} {both[1] - both[0]:+.1f}")
    count = {name: won.count(name) for name in ("before", "after", "tie")}
    result = {
        "before": asked.before,
        "after": asked.after,
        "judge": asked.judge,
        "pairs": len(shown),
        "won": count,
        "sign_test_p": round(sign_test(count["after"], count["before"]), 3),
        "share_after": round(1 - sum(one["share"] for one in found.values()) / len(shown), 3),
        "qualities": {name: means(list(found.values()), name) for name in (*LOOKS, *BRIEF)},
        "judged": {"/".join(which): one for which, one in found.items()},
    }
    named = f"{asked.before}-against-{asked.after}-{asked.set[:40]}"
    (RUNS / f"{named}.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    sheet([asked.before, asked.after], shown, RUNS / f"{named}.jpg")
    print(json.dumps({key: result[key] for key in ("pairs", "won", "sign_test_p", "share_after")}))
    print(f"look at them: {RUNS / named}.jpg")


if __name__ == "__main__":
    main()
