"""Opted-in paid judgment replays using synthetic connected providers."""

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx2
from openai import OpenAIError

from atlas import config
from atlas.harness.model_apis import api_of
from evals.proactivity.replay import run_case
from evals.proactivity.scoring import validate_cases
from evals.runner import WEAKER_MODEL

HERE = Path(__file__).parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Authorize real billed model calls against synthetic providers",
    )
    parser.add_argument("--model", action="append", dest="models")
    parser.add_argument("--case", action="append", dest="cases")
    parser.add_argument("--seconds", type=float, default=180)
    args = parser.parse_args()
    cases = json.loads((HERE / "cases.json").read_text())
    validate_cases(cases)
    if args.cases:
        cases = [case for case in cases if case["id"] in args.cases]
        if {case["id"] for case in cases} != set(args.cases):
            parser.error("Unknown case identifier")
    if not args.live:
        print(
            f"Validated {len(cases)} replay cases. "
            "Live judgment has not run; add --live explicitly."
        )
        return
    for model in dict.fromkeys(args.models or [config.language_model().model, WEAKER_MODEL]):
        key_name = api_of(model).key_name
        key = os.environ.get(key_name)
        if not key:
            parser.error(f"{key_name} is required for --live on {model}")
        results: list[dict[str, Any]] = []
        for case in cases:
            print(f"Running {model}: {case['id']}", flush=True)
            try:
                results.append(
                    run_case(
                        model,
                        case,
                        upstream=httpx2.AsyncHTTPTransport(),
                        mode="live",
                        key=key,
                        seconds=args.seconds,
                    )
                )
            except (OpenAIError, RuntimeError, ValueError, AssertionError) as error:
                results.append(
                    {
                        "case_id": case["id"],
                        "execution_status": "failed",
                        "judgment_status": "not_evaluated_failed",
                        "error_type": type(error).__name__,
                    }
                )
        output = (
            HERE / "results" / f"{datetime.now(UTC):%Y-%m-%d-%H%M%S}-{model.replace('/', '_')}.json"
        )
        output.write_text(
            json.dumps(
                {
                    "run_at": datetime.now(UTC).isoformat(),
                    "model": model,
                    "semantic_review": "pending_independent_human_review",
                    "cases": results,
                },
                indent=2,
            )
            + "\n"
        )
        print(output)


if __name__ == "__main__":
    main()
