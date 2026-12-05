"""What every Compose eval's run.py shares: which models to run (by default the production model and
a weaker one, as evals/README.md asks), the token trials to switch on in each case's profile, its
own Vault key, and its report written to the eval's results/."""

import argparse
import base64
import json
import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

type Json = dict[str, Any]

# Strong models hide prompt and schema problems; this one doesn't.
WEAKER_MODEL = "gpt-5.6-luna"


def models(description: str | None) -> list[str]:
    """The models the command line names with --model (repeatable), else production and weaker."""
    from atlas import config

    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--model", action="append", dest="models")
    return parser.parse_known_args()[0].models or [config.language_model().model, WEAKER_MODEL]


def token_trials() -> list[str]:
    """The token trials the command line switches on with --token-trial (repeatable), each once
    and in order; a name that isn't one of `config.TOKEN_TRIALS` is refused, since the profile
    would ignore it while the report is named for it."""
    from atlas import config

    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument(
        "--token-trial", action="append", dest="trials", default=[], choices=config.TOKEN_TRIALS
    )
    return sorted(set(parser.parse_known_args()[0].trials))


def trial_switches() -> str:
    """config.yaml's `token_trials:` block switching on the command line's token trials, for each
    case's profile; "" when it names none."""
    trials = token_trials()
    if not trials:
        return ""
    return "token_trials:\n" + "".join(f"  {trial}: on\n" for trial in trials)


def vault_key() -> str:
    """A case's profile's own Vault key, which every installed Atlas has: its sign-ins are kept
    sealed with it, so connecting an app needs one."""
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()


def write_report(here: Path, model: str, results: list[Json]) -> None:
    """results/<date>-<model>.json beside the eval (`+<trial>` for each token trial switched on),
    with the pass count printed."""
    passed = sum(bool(result["passed"]) for result in results)
    trials = token_trials()
    report: Json = {
        "model": model,
        "token_trials": trials,
        "run_at": datetime.now(UTC).isoformat(),
        "passed": passed,
        "total": len(results),
        "cases": results,
    }
    name = "+".join([model, *trials])
    out = here / "results" / f"{datetime.now(UTC):%Y-%m-%d}-{name}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(f"{name}: {passed}/{len(results)} -> {out.relative_to(here)}")
