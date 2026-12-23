"""Asks three judges what a user asks themselves: shown the request and two whole pictures, which
would you keep? They are there to say no to a change `judge.py` likes, since it likes added texture
and detail more than people do (README, "Which judge to believe").

PYTHONPATH=. uv run python evals/drawn-pictures/keep.py <version> <version> [--set test]
"""

import argparse
import json
import re
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from claude_cli import ask
from judge import pictures
from suite import RUNS, cases

JUDGES = ("claude-opus-5-6", "claude-fable-5-2", "claude-sonnet-5-6")
_SEEN = 1400
_ASKED = """\
You asked for a picture and got two, A and B. You are an ordinary person with a good eye, not a \
designer. Which one would you keep and use? Go by what you feel in the first few seconds of \
looking at each whole picture. Being busier, more detailed or more shaded is not in itself better \
or worse. Answer with JSON only: {"why": "under 20 words", "a": <how sure you are you'd keep A, 0 \
to 100; 50 means you can't choose>}"""


def kept(shares: Mapping[str, float]) -> bool:
    """Whether most of the judges would keep the second version's picture."""
    return sum(share > 0.5 for share in shares.values()) * 2 > len(shares)


def _one(judge: str, request: str, first: Path, second: Path) -> tuple[float, str]:
    """How sure the judge is of keeping `first`, 0 to 1, and why."""
    said = ""
    for _ in range(3):
        parts: Sequence[str | Path] = [
            *(f"The request: {request}", "Picture A.", first),
            *("Picture B.", second),
        ]
        said = ask(judge, _ASKED, parts, side=_SEEN)
        found = re.search(r"\{.*\}", said, re.S)
        try:
            answer: dict[str, Any] = json.loads(found.group()) if found else {}
            return float(answer["a"]) / 100, str(answer.get("why", ""))
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            continue
    raise ValueError(f"{judge} gave no number in {said[:200]!r}")


def second_kept(judge: str, request: str, first: Path, second: Path) -> tuple[float, str]:
    """How sure the judge is of keeping `second`, and why. Asked in both orders and averaged, since
    the place a picture is shown in sways a judge too."""
    there, _ = _one(judge, request, first, second)
    back, why = _one(judge, request, second, first)
    return (1 - there + back) / 2, why


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("--set", default="every", help="train, test, every, or names with commas")
    parser.add_argument("--at-once", type=int, default=16)
    asked = parser.parse_args()
    chosen = cases(asked.set)
    before, after = pictures(asked.before), pictures(asked.after)
    shown = [which for which in before if which in after and which[0] in chosen]

    def judged(job: tuple[tuple[str, str], str]) -> tuple[float, str]:
        which, judge = job
        return second_kept(judge, chosen[which[0]]["ask"], before[which], after[which])

    jobs = [(which, judge) for which in shown for judge in JUDGES]
    with ThreadPoolExecutor(asked.at_once) as pool:
        answers = dict(zip(jobs, pool.map(judged, jobs), strict=True))
    found = {which: {judge: answers[which, judge] for judge in JUDGES} for which in shown}
    for which, said in found.items():
        shares = " ".join(f"{100 * share:3.0f}" for share, _ in said.values())
        print(f"{'/'.join(which):30} {shares}  {said[JUDGES[0]][1]}")
    count = sum(
        kept({judge: share for judge, (share, _) in said.items()}) for said in found.values()
    )
    print(json.dumps({"pairs": len(shown), "keep_the_second": count}))
    out = RUNS / f"{asked.before}-or-{asked.after}-{asked.set[:40]}.json"
    out.write_text(json.dumps({"/".join(which): said for which, said in found.items()}, indent=1))


if __name__ == "__main__":
    main()
