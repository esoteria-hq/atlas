"""What every Compose eval's run.py shares: which models to run (by default the production model and
a weaker one, as evals/README.md asks), the token trials to switch on in each case's profile, its
own Vault key, and its report written to the eval's results/."""

import argparse
import base64
import json
import secrets
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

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
    """The token trials --token-trial switches on, each once and in order; a name that isn't one
    of `config.TOKEN_TRIALS` is refused, since the profile would ignore it."""
    from atlas import config

    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument(
        "--token-trial", action="append", dest="trials", default=[], choices=config.TOKEN_TRIALS
    )
    return sorted(set(parser.parse_known_args()[0].trials))


def trial_switches() -> str:
    trials = token_trials()
    if not trials:
        return ""
    return "token_trials:\n" + "".join(f"  {trial}: on\n" for trial in trials)


def vault_key() -> str:
    """A case's profile's own Vault key, which every installed Atlas has: its sign-ins are kept
    sealed with it, so connecting an app needs one."""
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()


@contextmanager
def task_models_file(home: Path, model: str) -> Generator[None]:
    """Point `paths.models_file()` at a throwaway copy with `model` as both main and reviewer
    model so `data_recipients` and Auto Review match the evaluated `--model`."""
    from atlas import paths

    original = paths.models_file
    shipped = original()
    settings = yaml.safe_load(shipped.read_text())
    settings["llm"]["model"] = model
    if isinstance(settings["llm"].get("reviewer"), dict):
        settings["llm"]["reviewer"]["model"] = model
    override = home / "models.yaml"
    override.write_text(yaml.safe_dump(settings))
    paths.models_file = lambda: override
    try:
        yield
    finally:
        paths.models_file = original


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
