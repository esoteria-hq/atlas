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

from atlas import browsing_place, config, key_file, paths, profile_tokens, speech_models
from atlas.harness import claude_subscription, codex_subscription, subscription_choice
from atlas.integrations import tokens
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


_OS_KEYCHAIN_LABELS = {
    "keychain": "macOS login Keychain",
    "secret_service": "Linux Secret Service",
    "credential_manager": "Windows Credential Manager",
}


def _find_vault_key() -> tuple[str | None, str | None]:
    """Return `(key_value, source_label)` from env, keys.env, or this OS's keychain."""
    if env := os.environ.get("ATLAS_VAULT_KEY", "").strip():
        return env, "environment"
    if filed := key_file.values(("ATLAS_VAULT_KEY",)).get("ATLAS_VAULT_KEY", "").strip():
        return filed, str(paths.key_file())
    if hit := key_file.os_keychain_vault_key():
        value, source = hit
        return value, _OS_KEYCHAIN_LABELS.get(source, source)
    return None, None


def _check_vault_key() -> Check:
    raw, source = _find_vault_key()
    if not raw or source is None:
        sealed = False
        if paths.database().is_file():
            try:
                with closing(db.open_database()) as conn:
                    sealed = vault.holds_sealed(conn)
            except (OSError, sqlite3.Error):
                sealed = False
        sealed = sealed or bool(tokens.sealed_files())
        if sys.platform == "darwin":
            return Check(
                name="vault_key",
                status="fail" if sealed else "warn",
                detail="Not in environment, keys.env, or unlocked macOS login Keychain.",
                fix=(
                    "Run `security unlock-keychain ~/Library/Keychains/login.keychain-db` over SSH "
                    f"or set ATLAS_VAULT_KEY in {paths.key_file()}."
                ),
            )
        return Check(
            name="vault_key",
            status="fail" if sealed else "warn",
            detail="ATLAS_VAULT_KEY is not set in environment or keys.env.",
            fix=f"Set ATLAS_VAULT_KEY in {paths.key_file()} or rerun the installer.",
        )

    os.environ["ATLAS_VAULT_KEY"] = raw
    key_bytes = tokens.vault_key_bytes(raw)
    if key_bytes is None:
        return Check(
            name="vault_key",
            status="fail",
            detail=f"ATLAS_VAULT_KEY from {source} is not a valid 32-byte URL-safe base64 key.",
            fix=f"Restore the original 32-byte ATLAS_VAULT_KEY in {paths.key_file()}.",
        )
    if paths.database().is_file():
        try:
            with closing(db.open_database()) as conn:
                if vault.holds_sealed(conn) and not vault.available():
                    return Check(
                        name="vault_key",
                        status="fail",
                        detail=f"ATLAS_VAULT_KEY from {source} does not match this Vault.",
                        fix="Restore the original ATLAS_VAULT_KEY used to seal this profile.",
                    )
        except (OSError, sqlite3.Error, vault.VaultUnavailable) as error:
            return Check(
                name="vault_key",
                status="fail",
                detail=f"Could not verify Vault key against profile DB: {error}",
            )
    unreadable = [p.name for p in tokens.sealed_files() if not tokens.opens_with(p, key_bytes)]
    if unreadable:
        return Check(
            name="vault_key",
            status="fail",
            detail=(
                f"ATLAS_VAULT_KEY from {source} could not open sealed credentials: "
                f"{', '.join(unreadable[:3])}."
            ),
            fix="Restore the original ATLAS_VAULT_KEY used to seal these credentials.",
        )
    return Check(name="vault_key", status="ok", detail=f"ATLAS_VAULT_KEY verified ({source}).")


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
    if not local_ok and isinstance(active, speech_models.LocalSpeechModel):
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
    typescript_pkg = checkout / "desktop" / "node_modules" / "typescript"
    if typescript_pkg.is_dir():
        return Check(
            name="canvas_compiler",
            status="ok",
            detail="Canvas compiler packages (typescript) present.",
        )
    return Check(
        name="canvas_compiler",
        status="warn",
        detail="Canvas compiler packages (typescript) not found in desktop/node_modules.",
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


def _is_snap_binary(found: str) -> bool:
    if sys.platform != "linux":
        return False
    if found.startswith("/snap/"):
        return True
    try:
        return str(Path(found).resolve()).startswith("/snap/")
    except OSError:
        return False


def _platform_chrome_candidates() -> list[Path]:
    if sys.platform == "darwin":
        return [
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            paths.user_applications_dir()
            / "Google Chrome.app"
            / "Contents"
            / "MacOS"
            / "Google Chrome",
        ]
    if sys.platform == "win32":
        roots = [
            os.environ.get("PROGRAMFILES", ""),
            os.environ.get("PROGRAMFILES(X86)", ""),
            os.environ.get("LOCALAPPDATA", ""),
        ]
        found = [
            Path(root) / "Google" / "Chrome" / "Application" / "chrome.exe"
            for root in roots
            if root
        ]
        if local := os.environ.get("LOCALAPPDATA", ""):
            found.append(Path(local) / "atlas" / "chrome" / "chrome.exe")
        return found
    return []


def _probe_cloud_computer(address: str) -> Check:
    key_path = paths.cloud_computer_key()
    if not key_path.is_file():
        return Check(
            name="browser",
            status="warn",
            detail=f"Cloud computer configured at {address}, but its key file is missing.",
            fix=(
                "Run `atlas cloud-computer smolvm` or `atlas cloud-computer docker` to issue a key."
            ),
        )
    try:
        key = key_path.read_text(encoding="utf-8").strip()
    except OSError:
        return Check(
            name="browser",
            status="warn",
            detail=f"Cloud computer configured at {address}, but its key file cannot be read.",
            fix="Check permissions on credentials/cloud-computer.key or re-run setup.",
        )
    req = Request(f"{address.rstrip('/')}/activity", headers={"Authorization": f"Bearer {key}"})
    try:
        with urlopen(req, timeout=1.5) as resp:
            if getattr(resp, "status", 200) == 200:
                return Check(
                    name="browser",
                    status="ok",
                    detail=f"Cloud computer reachable at {address}.",
                )
    except (URLError, OSError, ValueError):
        pass
    return Check(
        name="browser",
        status="warn",
        detail=f"Cloud computer configured at {address} is not currently reachable.",
        fix="Start it with `atlas cloud-computer smolvm` or `atlas cloud-computer docker`.",
    )


def _check_browser() -> Check:
    if address := config.cloud_computer_address():
        return _probe_cloud_computer(address)
    if atlas_chrome := browsing_place.atlas_chrome_address():
        return Check(
            name="browser",
            status="ok",
            detail=f"Atlas's Chrome configured at {atlas_chrome}.",
        )
    for candidate in _platform_chrome_candidates():
        if candidate.is_file():
            return Check(
                name="browser", status="ok", detail=f"Found browser binary at {candidate}."
            )
    for binary in ("google-chrome", "chromium", "chromium-browser", "chrome"):
        if (found := shutil.which(binary)) and not _is_snap_binary(found):
            return Check(name="browser", status="ok", detail=f"Found browser binary at {found}.")
    machine = platform.machine().lower()
    if sys.platform == "linux" and machine in ("aarch64", "arm64"):
        fix = (
            "Install system Chromium (not a snap), e.g. `sudo apt install chromium`, "
            "or run `atlas cloud-computer smolvm` / `atlas cloud-computer docker`."
        )
    else:
        fix = "Install Google Chrome or run the Atlas installer to set up Atlas's Chrome."
    return Check(
        name="browser",
        status="warn",
        detail="No usable Chrome/Chromium browser found.",
        fix=fix,
    )


def _check_engine() -> Check:
    server_url = "http://127.0.0.1:8700"
    token = ""
    for candidate in (paths.client_here_file(), paths.client_file()):
        try:
            raw_fields: object = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(raw_fields, dict):
            fields = cast(dict[str, object], raw_fields)
            raw_url = fields.get("server_url")
            if isinstance(raw_url, str) and raw_url.strip():
                server_url = raw_url.strip().rstrip("/")
            raw_token = fields.get("token")
            if isinstance(raw_token, str) and raw_token:
                token = raw_token
                break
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
    vault_check = _check_vault_key()
    return [
        _check_profile(),
        vault_check,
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
