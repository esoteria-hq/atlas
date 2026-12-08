"""`atlas doctor`: diagnose a self-hosted Atlas installation without printing secrets."""

import argparse
import json
import os
import platform
import shutil
import sqlite3
import sys
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal, cast
from urllib.error import URLError
from urllib.request import Request, urlopen

from atlas import config, key_file, paths, profile_tokens, speech_models
from atlas.harness import claude_subscription, codex_subscription, subscription_choice
from atlas.model_providers import provider
from atlas.store import db, model_holds, model_keys, vault
from atlas.voice import speech_keys

if TYPE_CHECKING:
    from atlas.linear_event_setup import CommandParsers

type Status = Literal["ok", "warn", "fail"]


@dataclass(frozen=True)
class Check:
    name: str
    status: Status
    detail: str
    fix: str | None = None


def add_command(commands: "CommandParsers") -> None:
    doctor = commands.add_parser(
        "doctor",
        help="check this Atlas profile, Vault key, AI model, speech, browser, web UI, and engine",
    )
    doctor.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="print machine-readable JSON instead of human-readable lines",
    )


def _load_vault_env_into_process() -> str | None:
    if env := os.environ.get("ATLAS_VAULT_KEY", "").strip():
        return env
    filed = key_file.values(("ATLAS_VAULT_KEY",)).get("ATLAS_VAULT_KEY", "").strip()
    if filed:
        os.environ["ATLAS_VAULT_KEY"] = filed
        return filed
    return None


def _check_profile() -> Check:
    home = paths.atlas_home()
    hashes = profile_tokens.all_token_hashes()
    devices = profile_tokens.list_device_tokens()
    if not hashes:
        return Check(
            name="profile",
            status="fail",
            detail=f"No profile token configured in {home}.",
            fix="Run `atlas setup` to create a profile token.",
        )
    parts = [f"home={home}", f"device_tokens={len(devices)}"]
    if paths.client_file().is_file():
        parts.append("client.json present")
    return Check(name="profile", status="ok", detail=", ".join(parts))


def _check_vault_key() -> Check:
    if os.environ.get("ATLAS_VAULT_KEY", "").strip():
        return Check(name="vault_key", status="ok", detail="ATLAS_VAULT_KEY loaded.")
    if key_file.values(("ATLAS_VAULT_KEY",)).get("ATLAS_VAULT_KEY", "").strip():
        return Check(name="vault_key", status="ok", detail=f"Found in {paths.key_file()}.")
    if sys.platform == "darwin":
        return Check(
            name="vault_key",
            status="warn",
            detail="Not in environment or keys.env (may be in macOS login Keychain).",
            fix="Run `security unlock-keychain ~/Library/Keychains/login.keychain-db` over SSH.",
        )
    sealed = False
    if paths.database().is_file():
        try:
            with closing(db.connect()) as conn:
                sealed = vault.holds_sealed(conn)
        except OSError:
            sealed = False
    return Check(
        name="vault_key",
        status="fail" if sealed else "warn",
        detail="ATLAS_VAULT_KEY is not set in environment or keys.env.",
        fix=f"Set ATLAS_VAULT_KEY in {paths.key_file()} or rerun the installer.",
    )


def _check_model() -> Check:
    try:
        with closing(db.connect()) as conn:
            hold = model_holds.raised(conn)
            sub = subscription_choice.chosen(conn)
            own = model_keys.saved(conn)
    except (OSError, sqlite3.Error) as error:
        return Check(name="model", status="fail", detail=f"Could not read profile DB: {error}")

    if hold is not None:
        return Check(
            name="model",
            status="warn",
            detail="Model calls are currently held due to a previous error.",
            fix="Check your API key or subscription with `atlas model status`.",
        )
    if sub == "chatgpt":
        if codex_subscription.users_codex() is not None:
            return Check(name="model", status="ok", detail="Using ChatGPT plan (codex).")
        return Check(
            name="model",
            status="warn",
            detail="ChatGPT plan selected, but codex CLI was not found.",
            fix="Install Codex or switch models with `atlas model set`.",
        )
    if sub == "claude":
        if claude_subscription.users_claude() is not None:
            return Check(name="model", status="ok", detail="Using Claude plan (claude).")
        return Check(
            name="model",
            status="warn",
            detail="Claude plan selected, but claude CLI was not found.",
            fix="Install Claude Code or switch models with `atlas model set`.",
        )
    if own is not None:
        shown = chosen.shown if (chosen := provider(own.provider)) else own.provider
        if own.refused_at is not None:
            return Check(
                name="model",
                status="warn",
                detail=f"{shown} ({own.model}) was refused.",
                fix="Update your key with `atlas model set <provider> <model>`.",
            )
        return Check(name="model", status="ok", detail=f"Using {shown} ({own.model}).")
    if config.secret("OPENAI_API_KEY"):
        return Check(name="model", status="ok", detail="Using OPENAI_API_KEY from environment.")
    return Check(
        name="model",
        status="warn",
        detail="No AI model configured yet.",
        fix="Run `atlas model set openai gpt-5.4` or `atlas model use claude`.",
    )


def _check_speech() -> Check:
    local_ok = speech_models.runtime_supported()
    try:
        with closing(db.connect()) as conn:
            active = speech_keys.active_speech_model(conn)
    except (OSError, sqlite3.Error):
        active = speech_keys.active_speech_model(None)
    if not local_ok and active == speech_models.PARAKEET_V3:
        return Check(
            name="speech",
            status="warn",
            detail="Local speech is unavailable on this platform and no cloud speech key is set.",
            fix=(
                "Add a cloud speech key in Settings › Speech"
                " or an OpenAI key in Settings › Language."
            ),
        )
    return Check(
        name="speech",
        status="ok",
        detail=f"Active speech backend: {active.name} (local_supported={local_ok}).",
    )


def _check_canvas_compiler() -> Check:
    checkout = paths.checkout()
    node_modules = checkout / "desktop" / "node_modules" / "esbuild"
    if node_modules.is_dir():
        return Check(
            name="canvas_compiler", status="ok", detail="esbuild compiler packages present."
        )
    return Check(
        name="canvas_compiler",
        status="warn",
        detail="Canvas compiler packages (esbuild) not found in desktop/node_modules.",
        fix="Run `uv run python scripts/install_canvas_compiler.py` or `bun install` in desktop/.",
    )


def _check_web_ui() -> Check:
    candidates: list[Path] = []
    if configured := os.environ.get("ATLAS_WEB_DIST", "").strip():
        candidates.append(Path(configured))
    candidates.append(paths.checkout() / "desktop" / "web" / "dist")
    candidates.append(Path(__file__).resolve().parent / "web_dist")
    for candidate in candidates:
        if (candidate / "web" / "index.html").is_file() or (candidate / "index.html").is_file():
            return Check(
                name="web_ui", status="ok", detail=f"Self-hosted web bundle at {candidate}."
            )
    return Check(
        name="web_ui",
        status="warn",
        detail="Self-hosted web UI bundle is not built yet.",
        fix="Run `bun run --cwd desktop web:build` to enable `/app` in a browser.",
    )


def _check_browser() -> Check:
    if config.secret("CLOUD_COMPUTER_URL"):
        return Check(name="browser", status="ok", detail="Cloud computer URL configured.")
    for binary in ("google-chrome", "chromium", "chromium-browser", "chrome"):
        if found := shutil.which(binary):
            return Check(name="browser", status="ok", detail=f"Found browser binary at {found}.")
    return Check(
        name="browser",
        status="warn",
        detail="No system Chrome/Chromium binary found on PATH.",
        fix="Install Chrome for Testing via the installer or configure CLOUD_COMPUTER_URL.",
    )


def _check_engine() -> Check:
    server_url = "http://127.0.0.1:8700"
    token = ""
    try:
        raw_fields: object = json.loads(paths.client_file().read_text(encoding="utf-8"))
        if isinstance(raw_fields, dict):
            fields = cast(dict[str, object], raw_fields)
            raw_url = fields.get("server_url")
            if isinstance(raw_url, str) and raw_url.strip():
                server_url = raw_url.strip().rstrip("/")
            raw_token = fields.get("token")
            if isinstance(raw_token, str):
                token = raw_token
    except (OSError, ValueError):
        pass
    if not token:
        return Check(
            name="engine",
            status="warn",
            detail=f"Cannot probe {server_url}/health without client.json token.",
        )
    req = Request(f"{server_url}/health", headers={"Authorization": f"Bearer {token}"})
    try:
        with urlopen(req, timeout=1.5) as resp:
            raw_body: object = json.loads(resp.read().decode("utf-8"))
            version: object = (
                cast(dict[str, object], raw_body).get("version", "unknown")
                if isinstance(raw_body, dict)
                else "unknown"
            )
            return Check(
                name="engine",
                status="ok",
                detail=f"Engine reachable at {server_url} (version {version}).",
            )
    except (URLError, OSError, ValueError):
        return Check(
            name="engine",
            status="warn",
            detail=f"Engine not currently reachable at {server_url}.",
            fix="Start it with `atlas serve` or check your service supervisor.",
        )


def collect_checks() -> list[Check]:
    _load_vault_env_into_process()
    return [
        _check_profile(),
        _check_vault_key(),
        _check_model(),
        _check_speech(),
        _check_browser(),
        _check_canvas_compiler(),
        _check_web_ui(),
        _check_engine(),
    ]


def run_command(args: argparse.Namespace, _parser: argparse.ArgumentParser) -> None:
    checks = collect_checks()
    failed = any(c.status == "fail" for c in checks)
    if getattr(args, "as_json", False):
        payload = {
            "platform": platform.system().lower(),
            "arch": platform.machine().lower(),
            "ok": not failed,
            "checks": [asdict(c) for c in checks],
        }
        print(json.dumps(payload, indent=2))
    else:
        for c in checks:
            tag = c.status.upper().ljust(4)
            print(f"[{tag}] {c.name}: {c.detail}")
            if c.fix:
                print(f"       fix: {c.fix}")
    if failed:
        sys.exit(1)
