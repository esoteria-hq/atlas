"""`atlas model-balance`: what is left on the account of the Model API the configured model runs
on, read with the server's key (api-docs.deepseek.com/api/get-user-balance), so an Admin tops it
up before an empty account refuses every user's calls (HTTP 402). Not the user's Atlas balance.
`atlas model-ready`: whether the server's key file has that API's key, and each Subagent type's
model's (but the video types', which without theirs are only not offered), which the deploy's
smoke check asks of every profile, so a release whose model has no key is rolled back rather than
failing every run."""

import argparse
import sys
from decimal import Decimal, InvalidOperation
from typing import Any, cast

import httpx

from atlas import config, trace_profiles
from atlas.config import VIDEO_MODELS
from atlas.harness.model_apis import ModelApi, api_of


def add_command(commands: Any) -> None:
    balance = commands.add_parser(
        "model-balance",
        help="what is left on the Model API's account (DeepSeek's), with the server's key",
    )
    balance.add_argument(
        "--floor", type=float, help="say it is low under this much, in the account's currency"
    )


def add_ready_command(commands: Any) -> None:
    commands.add_parser(
        "model-ready", help="whether the server has the key of the API the configured model runs on"
    )


def run_ready(parser: argparse.ArgumentParser) -> None:
    """Exits 1 naming the first missing key; never prints a key."""
    trace_profiles.server_keys()
    chat_models = {
        model for kind, model in config.subagent_models().items() if kind not in VIDEO_MODELS
    }
    for model in sorted({config.language_model().model, *chat_models}):
        api = api_of(model)
        if config.secret(api.key_name) is None:
            parser.exit(
                1, f"atlas model-ready: {model} runs on {api.name}, and {api.key_name} isn't set\n"
            )
        sys.stdout.write(f"{model} runs on {api.name}, and its key is set\n")


def run_command(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    trace_profiles.server_keys()
    api = api_of(config.language_model().model)
    with httpx.Client(timeout=15) as client:
        sys.stdout.write(balance_said(api, config.secret(api.key_name), args.floor, client))


def balance_said(api: ModelApi, key: str | None, floor: float | None, client: httpx.Client) -> str:
    """The account's state and balance as lines to print; never the key."""
    if api.balance_path is None:
        return f"{api.name} has no balance Atlas can read: see its own console\n"
    if key is None:
        return f"{api.name}'s balance needs {api.key_name}, which isn't set\n"
    try:
        answer = client.get(
            api.base_url + api.balance_path, headers={"Authorization": f"Bearer {key}"}
        )
    except httpx.HTTPError as failed:
        return f"{api.name}'s balance couldn't be read: {type(failed).__name__}\n"
    if answer.status_code != 200:
        return f"{api.name}'s balance couldn't be read: HTTP {answer.status_code}\n"
    try:
        body = cast(dict[str, Any], answer.json())
    except ValueError:
        return f"{api.name}'s balance couldn't be read: its answer wasn't JSON\n"
    state = (
        "available"
        if body.get("is_available")
        else "unavailable, calls are refused until it is topped up"
    )
    lines = [f"{api.name} account: {state}"]
    for info in cast(list[dict[str, Any]], body.get("balance_infos") or []):
        currency, total = info.get("currency"), info.get("total_balance")
        lines.append(
            f"{currency} {total} in all ({info.get('granted_balance')} granted, "
            f"{info.get('topped_up_balance')} topped up)"
        )
        if floor is not None and _under(total, floor):
            lines.append(f"low: under the {floor:.2f} floor, top up")
    return "".join(f"{line}\n" for line in lines)


def _under(total: object, floor: float) -> bool:
    """Whether DeepSeek's balance, a decimal string, is under `floor`; one that isn't a number
    is."""
    try:
        return Decimal(str(total)) < Decimal(str(floor))
    except InvalidOperation:
        return True
