"""compose-finds-thread: with an email open on screen, does a Compose press read that email's
thread, among others that share its subject or sender, and ask when nothing tells them apart?

Run from the repo root: `PYTHONPATH=. uv run python evals/compose-finds-thread/run.py`.
"""

import base64
import json
from pathlib import Path
from typing import Any

from evals.engine import engine
from evals.mailbox import MAIL
from evals.runner import models, write_report
from evals.scoring import thread_verdict

HERE = Path(__file__).parent

type Json = dict[str, Any]


def screen_of(case: Json) -> Json:
    screen: Json = dict(case["screen"])
    if picture := case.get("picture"):
        data = base64.b64encode((HERE / "pictures" / picture).read_bytes()).decode()
        screen["image"] = {"media_type": "image/png", "data": data}
    return screen


def run(model: str, cases: list[Json]) -> list[Json]:
    results: list[Json] = []
    for case in cases:
        with engine(model, MAIL) as atlas:
            press = atlas.press(case["instruction"], screen_of(case))
        verdict = thread_verdict(case["expect"], press)
        results.append({"name": case["name"], "expect": case["expect"], **vars(verdict)})
        print(f"{'pass' if verdict.passed else 'FAIL'}  {model}  {case['name']}")
    return results


def main() -> None:
    cases: list[Json] = json.loads((HERE / "cases.json").read_text())
    for model in models(__doc__.splitlines()[0] if __doc__ else None):
        write_report(HERE, model, run(model, cases))


if __name__ == "__main__":
    main()
