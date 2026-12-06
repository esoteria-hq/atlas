"""draft-quality: is what a Compose press writes only the text Tab would type, plain, whole, and
saying what the user asked for?

Run from the repo root: `PYTHONPATH=. uv run python evals/draft-quality/run.py`.
"""

import json
from pathlib import Path
from typing import Any

from evals.engine import engine
from evals.mailbox import MAIL
from evals.runner import models, write_report
from evals.scoring import draft_problems

HERE = Path(__file__).parent

type Json = dict[str, Any]


def run(model: str, cases: list[Json]) -> list[Json]:
    results: list[Json] = []
    for case in cases:
        with engine(model, MAIL, voice=case.get("voice")) as atlas:
            presses = [atlas.press(each["instruction"], each["screen"]) for each in case["presses"]]
        press = presses[-1]
        found = draft_problems(press.answer, case["mentions"])
        results.append(
            {"name": case["name"], "passed": not found, "problems": found, "answer": press.answer}
        )
        print(f"{'FAIL' if found else 'pass'}  {model}  {case['name']}  {'; '.join(found)}")
    return results


def main() -> None:
    cases: list[Json] = json.loads((HERE / "cases.json").read_text())
    for model in models(__doc__.splitlines()[0] if __doc__ else None):
        write_report(HERE, model, run(model, cases))


if __name__ == "__main__":
    main()
