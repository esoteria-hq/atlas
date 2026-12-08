"""`atlas model`: bare command reports the running model (for installers), plus headless
subcommands (`status`, `set`, `use`, `remove`) for configuring models over SSH/VPS."""

import argparse
import getpass
import os
import sys
from contextlib import closing
from typing import TYPE_CHECKING, cast

from pydantic import SecretStr

from atlas import key_file
from atlas.harness import claude_subscription, codex_subscription, subscription_choice
from atlas.model_providers import AddressRefused, ServerModel, provider, server_address
from atlas.store import db, model_holds, model_keys
from atlas.store.vault import VaultUnavailable

if TYPE_CHECKING:
    from atlas.linear_event_setup import CommandParsers


def add_command(commands: "CommandParsers") -> None:
    model = commands.add_parser(
        "model",
        help="show or configure the AI model this profile uses (no subcommand prints the "
        "installer's one-line check)",
    )
    sub = model.add_subparsers(dest="model_action")
    sub.add_parser(
        "status", help="print the configured model provider, model name, or subscription"
    )

    setter = sub.add_parser("set", help="save an API key and model in the profile Vault")
    setter.add_argument(
        "provider",
        help="provider name (openai, anthropic, gemini, openrouter, deepseek, kimi, model-server)",
    )
    setter.add_argument("model_name", help="model identifier, e.g. gpt-5.4 or claude-sonnet-4-6")
    setter.add_argument("--key", help="API key (prefer --key-stdin or interactive prompt)")
    setter.add_argument(
        "--key-stdin",
        action="store_true",
        help="read the API key from stdin",
    )
    setter.add_argument(
        "--base-url",
        help="base URL for model-server (e.g. http://localhost:11434)",
    )

    use_cmd = sub.add_parser("use", help="use a local Claude or ChatGPT subscription CLI")
    use_cmd.add_argument("subscription", choices=("claude", "chatgpt"))

    sub.add_parser("remove", help="remove the saved model key or leave the active subscription")


def _ensure_vault_key_loaded() -> None:
    if os.environ.get("ATLAS_VAULT_KEY", "").strip():
        return
    if filed := key_file.values(("ATLAS_VAULT_KEY",)).get("ATLAS_VAULT_KEY", "").strip():
        os.environ["ATLAS_VAULT_KEY"] = filed
        return
    if keychain := key_file.macos_keychain_vault_key():
        os.environ["ATLAS_VAULT_KEY"] = keychain


def _bare_model() -> None:
    with closing(db.connect()) as database:
        if model_holds.raised(database) is not None:
            return
        on = subscription_choice.chosen(database)
        own = model_keys.saved(database)
    if on == "chatgpt":
        if codex_subscription.users_codex() is not None:
            print("Atlas already runs on your ChatGPT plan.")
    elif on == "claude":
        if claude_subscription.users_claude() is not None:
            print("Atlas already runs on your Claude plan.")
    elif own is not None and own.refused_at is None and (chosen := provider(own.provider)):
        print(f"Atlas already runs on your own {chosen.shown} key.")


def _status() -> None:
    with closing(db.connect()) as database:
        hold = model_holds.raised(database)
        on = subscription_choice.chosen(database)
        own = model_keys.saved(database)
    if on == "chatgpt":
        installed = codex_subscription.users_codex() is not None
        print(f"Subscription: ChatGPT (codex installed={installed})")
    elif on == "claude":
        installed = claude_subscription.users_claude() is not None
        print(f"Subscription: Claude (claude installed={installed})")
    elif own is not None:
        shown = chosen.shown if (chosen := provider(own.provider)) else own.provider
        state = "refused" if own.refused_at is not None else "active"
        extra = f" at {own.server.address}" if own.server else ""
        print(f"Own key: {shown} / {own.model}{extra} ({state})")
    else:
        print("No model configured.")
    if hold is not None:
        print("Warning: model calls are currently held.")


def _read_key(args: argparse.Namespace, provider_name: str) -> str:
    if getattr(args, "key", None) is not None:
        return str(args.key).strip()
    if getattr(args, "key_stdin", False) or not sys.stdin.isatty():
        return sys.stdin.readline().strip()
    if provider_name == "model-server":
        return getpass.getpass("API key (leave blank if not required): ").strip()
    return getpass.getpass(f"{provider_name} API key: ").strip()


def run_command(args: argparse.Namespace, parser: argparse.ArgumentParser, *, now: float) -> None:
    action = getattr(args, "model_action", None)
    if action is None:
        _bare_model()
        return
    _ensure_vault_key_loaded()
    if action == "status":
        _status()
        return
    if action == "set":
        provider_name = str(args.provider).strip().lower()
        model_name = str(args.model_name).strip()
        raw_key = _read_key(args, provider_name)
        server: ServerModel | None = None
        if provider_name == "model-server":
            raw_url = str(getattr(args, "base_url", "") or "").strip()
            if not raw_url:
                parser.exit(2, "atlas model set model-server requires --base-url\n")
            try:
                normalized = server_address(raw_url).url
            except AddressRefused as error:
                parser.exit(2, f"atlas model set: {error}\n")
            server = ServerModel(address=normalized, window=None, acts=True, sees=False)
        try:
            with closing(db.connect()) as database:
                own = model_keys.save(
                    database,
                    provider_name,
                    model_name,
                    SecretStr(raw_key),
                    now=now,
                    server=server,
                )
        except (model_keys.KeyRefused, VaultUnavailable) as error:
            parser.exit(1, f"atlas model set: {error}\n")
        shown = chosen.shown if (chosen := provider(own.provider)) else own.provider
        print(f"Saved {shown} ({own.model}).")
        return
    if action == "use":
        sub_name = cast(model_keys.SubscriptionName, args.subscription)
        if sub_name == "claude" and claude_subscription.users_claude() is None:
            parser.exit(1, "atlas model use claude: claude CLI not found on PATH.\n")
        if sub_name == "chatgpt" and codex_subscription.users_codex() is None:
            parser.exit(1, "atlas model use chatgpt: codex CLI not found on PATH.\n")
        with closing(db.connect()) as database:
            model_keys.choose_subscription(database, sub_name, now=now)
        print(f"Atlas now uses your {sub_name} subscription.")
        return
    if action == "remove":
        with closing(db.connect()) as database:
            removed_key = model_keys.remove(database)
            left_sub = model_keys.leave_subscription(database)
        if removed_key or left_sub:
            print("Removed saved model configuration.")
        else:
            print("No saved model configuration to remove.")
