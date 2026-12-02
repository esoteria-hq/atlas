"""Does the Lessons review learn only what the user's actions show? Each case in `cases.py` is a
labelled Cards log; the run sends it through the review's own material, instructions and call
(`api.lessons_review.request`), reads the answer as the job does and keeps what code keeps
(`store.lesson_rules.judged`), then checks the kept edits, lapses included, against what a good
review does.

    DEEPSEEK_API_KEY=sk-... PYTHONPATH=. uv run python -m evals.lessons.run [--model M]
        [--repeat N] [--case NAME]

Paid (one side call a case and repeat) and never part of scripts/check; the report goes to
results/."""

import argparse
import asyncio
import os
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any

from openai import AsyncOpenAI

HERE = Path(__file__).parent

type Json = dict[str, Any]


async def scored(case: Any, model: str, openai: AsyncOpenAI) -> Json:
    """One case through the review's call and code's checks, scored."""
    from atlas import config
    from atlas.api.lessons_review import answered, request
    from atlas.harness.openai_transport import OpenAITransport
    from atlas.side_model import SideModel
    from atlas.store import lesson_rules
    from evals.lessons.cases import NOW, UTC

    side = SideModel(
        OpenAITransport(openai, model=model, profile="eval"),
        config.language_model().effort.memory_upkeep,
    )
    material = lesson_rules.prepare(case.lines, case.lessons, case.removed, zone=UTC, now=NOW)
    reply = await side.transport.reply(request(material, case.preferences, case.checks, side))
    proposed = answered(reply.text)
    judged = lesson_rules.judged(material, proposed)
    written = [*material.lapsed, *judged.kept]
    failed = case.check(written)
    return {
        "case": case.name,
        "good": case.good,
        "passed": failed is None,
        "why": failed,
        "proposed": [asdict(each) for each in proposed],
        "kept": [repr(each) for each in written],
        "refused": [
            f"{each.proposed.words or each.proposed.line}: {each.reason}" for each in judged.refused
        ],
    }


def main() -> None:
    os.environ["ATLAS_HOME"] = tempfile.mkdtemp(prefix="atlas-eval-")
    from atlas import config
    from atlas.harness.model_apis import api_of
    from atlas.harness.openai_transport import client_from_config
    from evals.lessons.cases import CASES
    from evals.runner import write_report

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", action="append", dest="models")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--case", action="append", dest="cases")
    args = parser.parse_args()
    chosen = [case for case in CASES if not args.cases or case.name in args.cases]
    for model in args.models or [config.language_model().model]:
        openai = client_from_config(model)
        if openai is None:
            raise SystemExit(f"Set {api_of(model).key_name} to run {model}.")

        async def every(client: AsyncOpenAI = openai, name: str = model) -> list[Json]:
            runs = [scored(case, name, client) for _ in range(args.repeat) for case in chosen]
            return list(await asyncio.gather(*runs))

        results = asyncio.run(every())
        for result in results:
            print(("pass " if result["passed"] else "FAIL ") + result["case"], result["why"] or "")
        write_report(HERE, model, results)


if __name__ == "__main__":
    main()
