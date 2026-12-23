"""Every path the engine uses: the profile's files under ATLAS_HOME, the repo's model choices,
the server's shared layout (sockets, gateway registry), and where the programs it starts live.

Nothing else in the engine spells out ~/.atlas or a file location.
"""

import errno
import hashlib
import os
import shutil
import sys
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date
from functools import cache
from pathlib import Path, PurePosixPath
from typing import Literal

from atlas import install_git

# Windows's own folders, without which a program on a PC can't load the system's libraries or
# find the user's home, temporary folder and settings.
WINDOWS_OWN = (
    "SYSTEMROOT",
    "COMSPEC",
    "TEMP",
    "TMP",
    "PATHEXT",
    "USERPROFILE",
    "LOCALAPPDATA",
    "APPDATA",
)


def windows_own() -> tuple[str, ...]:
    """`WINDOWS_OWN` on a PC, none elsewhere: read when a program starts, not when this loads."""
    return WINDOWS_OWN if sys.platform == "win32" else ()


# The PATH every program the engine starts runs with (git, LibreOffice, Poppler): the server's apt
# packages in /usr/bin, a Mac's Homebrew's, and on Windows each program's own folder, which
# LibreOffice's installer leaves off the user's PATH.
if sys.platform == "win32":
    _WINDOWS = os.environ.get("SYSTEMROOT", r"C:\Windows")
    _INSTALLED = os.environ.get("PROGRAMFILES", r"C:\Program Files")
    # The install's own git first: scripts/install.ps1 keeps MinGit beside the code.
    PROGRAMS = os.pathsep.join(
        (
            *map(str, install_git.folders(Path(__file__).resolve().parents[2] / "git")),
            rf"{_WINDOWS}\System32",
            _WINDOWS,
            rf"{_INSTALLED}\Git\cmd",
            rf"{_INSTALLED}\LibreOffice\program",
            rf"{_INSTALLED}\nodejs",
            rf"{os.environ.get('LOCALAPPDATA', '')}\Microsoft\WinGet\Links",
        )
    )
    # UTF-8 for the engine's Python workers, which would otherwise write in the user's code page.
    _PROGRAMS_SEE = WINDOWS_OWN
    _PLATFORM = {"PYTHONUTF8": "1"}
else:
    PROGRAMS = "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"
    # What a program the engine starts may see of the engine's environment besides PATH: its
    # language and temporary folder, never the server's keys (the Vault's among them).
    _PROGRAMS_SEE = ("LANG", "LC_ALL", "TMPDIR")
    _PLATFORM: dict[str, str] = {}
# The pools a program the engine starts would size by the machine's cores, held to one size, so a
# document worker's memory cap holds the same on 2 cores as on 64 (OpenBLAS, glibc's malloc arenas).
_ONE_POOL = {"OPENBLAS_NUM_THREADS": "1", "MALLOC_ARENA_MAX": "2", "MAX_CONCURRENCY": "1"}


def program_environment() -> dict[str, str]:
    """The whole environment of a program the engine starts (ffmpeg, Node, LibreOffice, Poppler, a
    file parser): PATH and `_PROGRAMS_SEE`, so none inherits a key it could pass on, and
    `_ONE_POOL`, so what it reserves doesn't grow with the machine's cores."""
    return {
        "PATH": PROGRAMS,
        **{name: os.environ[name] for name in _PROGRAMS_SEE if name in os.environ},
        **_ONE_POOL,
        **_PLATFORM,
    }


_SUPERVISOR_SEE = (
    "HOME",
    "XDG_RUNTIME_DIR",
    "DBUS_SESSION_BUS_ADDRESS",
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "ATLAS_HOME",
    "ATLAS_INSTALL_DIR",
)


def supervisor_environment() -> dict[str, str]:
    """Environment for OS service supervisors (`systemctl --user`, `launchctl`, `schtasks`):
    `program_environment()` plus user-session vars, never API or Vault keys."""
    env = program_environment()
    for name in _SUPERVISOR_SEE:
        if value := os.environ.get(name):
            env[name] = value
    return env


@cache
def program(name: str) -> str:
    """The full path of the program `name` on `PROGRAMS`, which the engine starts it by: Windows
    looks for a program on the engine's own PATH, never on the PATH it is given. Raises
    FileNotFoundError when it isn't there."""
    found = shutil.which(name, path=PROGRAMS)
    if found is None:
        raise FileNotFoundError(errno.ENOENT, f"{name} isn't in {PROGRAMS}", name)
    return found


def default_atlas_home() -> Path:
    """The default profile folder when $ATLAS_HOME isn't set."""
    return Path.home() / ".atlas"


def atlas_home() -> Path:
    """The profile's home: $ATLAS_HOME when set, otherwise ~/.atlas."""
    override = os.environ.get("ATLAS_HOME")
    return Path(override) if override else default_atlas_home()


@contextmanager
def profile_at(home: Path | str) -> Generator[None]:
    """The process's profile is the one at `home` while the block runs; ATLAS_HOME is put back
    after, unset if it was."""
    before = os.environ.get("ATLAS_HOME")
    os.environ["ATLAS_HOME"] = str(home)
    try:
        yield
    finally:
        if before is None:
            os.environ.pop("ATLAS_HOME", None)
        else:
            os.environ["ATLAS_HOME"] = before


def users_program(name: str, places: tuple[str, ...]) -> Path | None:
    """The user's own program `name` (their Claude Code, their Codex): on the engine's PATH, else
    the first of `places` (`~` their home folder) that runs; None when it isn't installed."""
    if found := shutil.which(name):
        return Path(found)
    expanded = (Path(place).expanduser() for place in places)
    return next((at for at in expanded if at.is_file() and os.access(at, os.X_OK)), None)


def expand_user_path(path: str | Path) -> Path:
    """Resolve a user-chosen path (such as an Atlas Code workspace), expanding a leading `~`."""
    return Path(path).expanduser()


def checkout() -> Path:
    """The checkout this code runs from, which holds `cloud_computer/` and `infra/` beside it."""
    return Path(__file__).resolve().parent.parent


def models_file() -> Path:
    """config/models.yaml, shipped with the code rather than kept per profile."""
    return Path(__file__).resolve().parent.parent / "config" / "models.yaml"


def release_file() -> Path:
    """The server release's commit stamp, beside its code; absent in development."""
    return Path(__file__).resolve().parent.parent / "RELEASE"


def config_file(home: Path | None = None) -> Path:
    """config.yaml in this profile's home, or in `home` (another profile's, as root reads it)."""
    return (home or atlas_home()) / "config.yaml"


def key_file(home: Path | None = None) -> Path:
    """The profile's key file, keys.env: one `NAME=value` per line, which the installer's service
    reads into the engine's environment as it starts."""
    return (home or atlas_home()) / "keys.env"


def hosted_mcp_catalog_file() -> Path:
    """Inspected hosted MCP preset metadata shipped with the engine."""
    return Path(__file__).with_name("hosted_mcp_catalog.json")


def ui_map_file() -> Path:
    """The map of the desktop app's screens `ui_map` reads, shipped with the engine."""
    return Path(__file__).with_name("ui_map.json")


def database(home: Path | None = None) -> Path:
    """atlas.db in this profile's home, or in `home` (another profile's, as root reads it)."""
    return (home or atlas_home()) / "atlas.db"


def token_hash() -> Path:
    """The SHA-256 of the user's token; the token itself is never stored."""
    return atlas_home() / "token.sha256"


def device_tokens() -> Path:
    """Per-device token records (id, name, sha256, created_at); raw tokens are never stored."""
    return atlas_home() / "tokens.json"


def client_file() -> Path:
    """client.json: the server and token the desktop app on this computer connects with
    (desktop/src/main/connection.ts reads it from the same home)."""
    return atlas_home() / "client.json"


def client_here_file() -> Path:
    """client-here.json: the Atlas on this computer's own client.json, set aside while the app here
    connects to Atlas on another computer, and put back by the app's Use this Mac
    (desktop/src/main/where-atlas-runs.ts)."""
    return atlas_home() / "client-here.json"


def local_models_dir() -> Path:
    """models/: the local speech runtime and the model weights it runs (`atlas.local_models`)."""
    return atlas_home() / "models"


def smolvm_dir() -> Path:
    """smolvm/: the on-demand smolvm runtime, VM state, and checkpoints (`atlas.smolvm_runtime`)."""
    return atlas_home() / "smolvm"


def credentials_dir() -> Path:
    """credentials/: each connection's OAuth tokens, one 0600 file each, in a 0700 folder."""
    return atlas_home() / "credentials"


def engine_cant_start() -> Path:
    """engine-cant-start.txt: why the engine last stopped as it started, for the app on this
    computer to show while it can't reach it; gone once an engine starts (`vault_key_needed`).
    The Mac launch agent's shell writes it too (scripts/install-unix/services.sh)."""
    return atlas_home() / "engine-cant-start.txt"


def sign_in_registration(provider: str, at: str | None = None) -> Path:
    """credentials/<provider>-registration.json: the OAuth clients this profile registered for
    itself with a provider that takes no client of Esoteria's (Apollo), one per return address;
    for an app at the user's own address (n8n), one file for each address `at`, named by its
    digest."""
    if at is None:
        return credentials_dir() / f"{provider}-registration.json"
    digest = hashlib.sha256(at.encode()).hexdigest()[:16]
    return credentials_dir() / f"{provider}-{digest}-registration.json"


def own_app(provider: str) -> Path:
    """credentials/<provider>-own-app.json: the client ID and secret of the app the user registered
    with a provider themselves, for an Atlas with no client of Esoteria's there."""
    return credentials_dir() / f"{provider}-own-app.json"


def cloud_computer_key() -> Path:
    """credentials/cloud-computer.key: the key the profile's cloud computer answers to."""
    return credentials_dir() / "cloud-computer.key"


def atlas_chrome_key() -> Path:
    """credentials/atlas-chrome.key: the key Atlas's Chrome on the user's computer answers to."""
    return credentials_dir() / "atlas-chrome.key"


def atlas_chrome_dir() -> Path:
    """atlas-chrome/: Atlas's Chrome's own service folder, its profile and sign-ins, and the hash
    of its key (`key.sha256`) it is started with."""
    return atlas_home() / "atlas-chrome"


def memories_dir(home: Path | None = None) -> Path:
    """memories/: USER.md, MEMORY.md, YOUR_VOICE.md, their change log, Archived memory and the
    daily files."""
    return (home or atlas_home()) / "memories"


def user_file() -> Path:
    """memories/USER.md: the user (Name, What to call them, Timezone, Notes, Context), in each new
    session's prompt."""
    return atlas_home() / "memories" / "USER.md"


def open_items_file() -> Path:
    """memories/OPEN_ITEMS.md: every Open item as one block, as Atlas reads and edits them."""
    return atlas_home() / "memories" / "OPEN_ITEMS.md"


def heartbeat_file() -> Path:
    """memories/HEARTBEAT.md: the user's standing checks, one per line, run by every round."""
    return atlas_home() / "memories" / "HEARTBEAT.md"


def closed_items_file() -> Path:
    """memories/CLOSED_ITEMS.md: every closed Open item with when and why, kept forever."""
    return atlas_home() / "memories" / "CLOSED_ITEMS.md"


def memory_file() -> Path:
    """memories/MEMORY.md: Facts, How you sell and Preferences, in each new session's prompt."""
    return atlas_home() / "memories" / "MEMORY.md"


def memory_log_file() -> Path:
    """memories/changes.jsonl: every change written to USER.md and MEMORY.md, one JSON object a
    line, oldest first (`atlas.memory.log`)."""
    return atlas_home() / "memories" / "changes.jsonl"


def lessons_file() -> Path:
    """memories/LESSONS.md: what Atlas noticed from what the user did with the cards it brought
    unasked, one lesson a line, which every run of Atlas's own work reads
    (`atlas.memory.lessons`)."""
    return atlas_home() / "memories" / "LESSONS.md"


def lessons_log_file() -> Path:
    """memories/lessons.jsonl: every change written to LESSONS.md, one JSON object a line, oldest
    first, so Undo puts a line back exactly and the review knows what the user removed."""
    return atlas_home() / "memories" / "lessons.jsonl"


def now_file() -> Path:
    """memories/NOW.md: cached active focus and already-handled / in-flight suppression list
    refreshed by memory upkeep (`atlas.memory.now_focus`)."""
    return atlas_home() / "memories" / "NOW.md"


def forget_everything_lock() -> Path:
    """forget-everything.lock: the process-held fence that keeps new work from starting while
    Forget everything runs (`store.forget_hold`)."""
    return atlas_home() / "forget-everything.lock"


def archived_memory_file() -> Path:
    """memories/archived.jsonl: Archived memory, the lines moved out of USER.md and MEMORY.md to
    keep them within their limit, one JSON object a line; never in the prompt
    (`atlas.memory.archive`)."""
    return atlas_home() / "memories" / "archived.jsonl"


def daily_dir() -> Path:
    """memories/daily/: the daily files, one per day in the user's time zone
    (`atlas.memory.daily`)."""
    return atlas_home() / "memories" / "daily"


def daily_file(day: date) -> Path:
    """memories/daily/YYYY-MM-DD.jsonl: what Atlas learned that day, one learning a line."""
    return daily_dir() / f"{day.isoformat()}.jsonl"


def your_voice_file() -> Path:
    """memories/YOUR_VOICE.md: how the user writes, which GetUserVoice reads when Atlas writes as
    them; its modification time is when it was learned."""
    return atlas_home() / "memories" / "YOUR_VOICE.md"


def your_voice_word_file() -> Path:
    """The user's own word on their voice (lines they put their way, lines they said aren't them),
    kept through every time the voice is learned again
    (memories/YOUR_VOICE.rep.json; allow-word: rep)."""
    return atlas_home() / "memories" / "YOUR_VOICE.rep.json"


def saved_dir(home: Path | None = None) -> Path:
    """saved/: each session's saved results, a folder per session (`atlas.store.saved_results`)."""
    return (home or atlas_home()) / "saved"


def parsed_docs_dir(home: Path | None = None) -> Path:
    """parsed-docs/: content-addressed parsed text sidecars and `parse-manifest.json` for binary
    documents (`atlas.store.parsed_sidecars`)."""
    return (home or atlas_home()) / "parsed-docs"


def references_dir(home: Path | None = None) -> Path:
    """references/: files the user saved as durable references (`atlas.store.references`)."""
    return (home or atlas_home()) / "references"


# The held copy of the Rolodex a reading's or its check's code works in (`store.rolodex_held`):
# its folder and its index; None outside one.
ROLODEX_HELD: ContextVar[tuple[Path, Path] | None] = ContextVar("rolodex_held", default=None)


def rolodex_dir(home: Path | None = None) -> Path:
    """rolodex/: the Rolodex, a git repo of markdown pages Atlas writes (RULES.md, index.md,
    log.md, people/, companies/, raw/); only `atlas.store.rolodex_pages` writes it. Inside a
    held copy (`ROLODEX_HELD`) and with no `home` given, that copy's folder."""
    if home is None and (held := ROLODEX_HELD.get()) is not None:
        return held[0]
    return (home or atlas_home()) / "rolodex"


def rolodex_index() -> Path:
    """rolodex-index.db: the throwaway index of the Rolodex's pages, rebuilt from the files;
    inside a held copy, that copy's own."""
    if (held := ROLODEX_HELD.get()) is not None:
        return held[1]
    return atlas_home() / "rolodex-index.db"


def rolodex_held_dir() -> Path:
    """rolodex-held/: each reading's held copy of the Rolodex, a git worktree of it named by the
    reading's task, beside its own index (`<task>.db`), until the reading's check ends."""
    return atlas_home() / "rolodex-held"


def rolodex_uploads_dir() -> Path:
    """rolodex-uploads/: the CSVs and LinkedIn files the user handed in, kept until a reading
    reads them into the Rolodex's pages (0700)."""
    return atlas_home() / "rolodex-uploads"


def rolodex_lock() -> Path:
    """rolodex.lock: held while one change is written and committed, so changes go one at a
    time across the engine's and the worker's processes."""
    return atlas_home() / "rolodex.lock"


def recordings_dir() -> Path:
    """Completed meeting audio retained for transcription and retries."""
    return atlas_home() / "recordings"


def desktop_crashes_dir() -> Path:
    """The user's desktops' crash reports (minidumps), newest kept (`atlas.api.desktop_crashes`)."""
    return atlas_home() / "desktop-crashes"


def desktop_logs_dir() -> Path:
    """The desktop logs an older Atlas kept when the user sent them (Send logs to Esoteria); only
    Forget everything reads it now, to delete what is left there."""
    return atlas_home() / "desktop-logs"


def feedback_diagnostics_dir() -> Path:
    """Opt-in masked diagnostic snapshots attached to feedback notes (0700, newest kept)."""
    return atlas_home() / "feedback-diagnostics"


def service_logs_dir(platform: str = sys.platform, code: Path | None = None) -> Path | None:
    """Where a Self-hosted Atlas's engine (`engine.log`) and Chrome (`chrome.log`) write logs:
    `~/Library/Logs/Atlas` on a Mac, `<install_dir>/logs` on Windows (or
    `%LOCALAPPDATA%\\atlas\\logs`) and on Linux without systemd, else None where systemd's journal
    keeps them."""
    if platform == "darwin":
        return Path.home() / "Library" / "Logs" / "Atlas"
    installed = install_log(code)
    if platform == "win32":
        if installed is not None:
            return installed.parent / "logs"
        local = os.environ.get("LOCALAPPDATA")
        base = Path(local) if local else Path.home() / "AppData" / "Local"
        return base / "atlas" / "logs"
    if installed is not None and (installed.parent / "logs").is_dir():
        return installed.parent / "logs"
    return None


def install_log(code: Path | None = None) -> Path | None:
    """install.log: what the last run of `scripts/install.sh` did, beside the checkout (`code`,
    this one by default) it set up in `$ATLAS_INSTALL_DIR`, which it marks `.atlas-install`; None
    for a checkout it didn't set up, a developer's."""
    folder = (code or checkout()).parent
    return folder / "install.log" if (folder / ".atlas-install").exists() else None


def install_dir(platform: str = sys.platform) -> Path:
    """Where the native installer places Atlas's code, settings, and helper scripts."""
    if configured := os.environ.get("ATLAS_INSTALL_DIR", "").strip():
        return Path(configured)
    if platform == "win32":
        local = os.environ.get("LOCALAPPDATA", "").strip()
        return Path(local) / "atlas" if local else Path.home() / "AppData" / "Local" / "atlas"
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / "atlas"


def systemd_user_unit(unit_name: str) -> Path:
    """Path to a user systemd unit file under XDG_CONFIG_HOME (default ~/.config/systemd/user)."""
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "systemd" / "user" / unit_name


def mac_launch_agent(label: str) -> Path:
    """Path to a macOS LaunchAgent plist under ~/Library/LaunchAgents."""
    return Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"


def user_applications_dir() -> Path:
    """Per-user Applications directory under the home folder."""
    return Path.home() / "Applications"


def codex_dir() -> Path:
    """codex/: a folder for each of the user's own Codex programs a chat on their ChatGPT
    subscription starts, gone when it ends (`harness.codex_subscription.work_folder`)."""
    return atlas_home() / "codex"


def plans_dir() -> Path:
    """plans/: the plans' programs signed in to accounts for Atlas alone, one folder each
    (`plan_sign_in_dir`). The programs write their logins there, never Atlas, so it isn't in
    credentials/. The desktop's sign-in makes it and each folder the profile's alone (0700); the
    engine never makes them, and starts no program on a folder that isn't there."""
    return atlas_home() / "plans"


def plan_sign_in_dir(name: Literal["claude", "chatgpt"]) -> Path:
    """plans/<name>/: the user's own Claude Code (its CLAUDE_CONFIG_DIR) or Codex (its CODEX_HOME)
    signed in to an account for Atlas alone, so the one their terminal uses stays as it is. The
    desktop names it by the same rule (`desktop/src/main/self-hosting/plan-programs.ts`)."""
    return plans_dir() / name


def plan_sign_out_due(name: Literal["claude", "chatgpt"]) -> Path:
    """plans/<name>.sign-out-due: Forget everything kept `plan_sign_in_dir(name)` because its
    program didn't sign out, so nothing starts the program there until a sign-in for Atlas alone
    or Forget everything run again."""
    return plans_dir() / f"{name}.sign-out-due"


# The server's layout, outside any profile (docs/adr/2026-10-09-profiles-listen-on-unix-sockets.md).
PROFILE_HOMES = Path("/srv/atlas/profiles")
# The server-wide API keys (root, 0600) systemd gives each profile's services (`set-key`).
SERVER_KEYS = Path("/etc/atlas/keys.env")
DELETED_HOMES = Path("/srv/atlas/deleted")
PROFILE_SOCKETS = Path("/run/atlas")
GATEWAY_SOCKET = Path("/run/atlas-gateway/gateway.sock")
GATEWAY_REGISTRY = Path("/etc/atlas/gateway-registry.json")
# The gateway's Accounts and Devices (`atlas.gateway.accounts`): atlas-gateway's, and root's.
GATEWAY_ACCOUNTS = Path("/var/lib/atlas-gateway/accounts.db")
SERVER_URL = Path("/etc/atlas/server-url")
# Where the builder's emails come from (`atlas.builder.letters`).
SERVER_EMAIL = Path("/etc/atlas/email.json")
# What the gateway and the builder are set to that isn't secret: Stripe's Price, the most users
# this server holds, the downloads address (`atlas.gateway.settings`).
GATEWAY_SETTINGS = Path("/etc/atlas/gateway.json")
# The release the server runs now (`scripts/release.py`, stamped RELEASE).
LIVE_RELEASE = Path("/opt/atlas/current")
# The machine broker (`atlas machines`, root): its socket, where any local user may connect and
# the kernel tells it who did; its AWS settings; and its records of each profile's machine.
MACHINE_BROKER_SOCKET = Path("/run/atlas-machines/broker.sock")
MACHINE_SETTINGS = Path("/etc/atlas/machines.json")
MACHINE_RECORDS = Path("/var/lib/atlas-machines/machines.json")
# The route broker (`atlas routes`, root): its socket, its settings and the registry's lock
# (docs/adr/2026-10-17-the-route-broker-routes-notices-by-verified-accounts.md).
ROUTE_BROKER_SOCKET = Path("/run/atlas-routes/broker.sock")
ROUTE_SETTINGS = Path("/etc/atlas/routes.json")
REGISTRY_LOCK = Path("/etc/atlas/profilectl.lock")
# Each profile's daily backups (`infra/server/profile_backup.py`, root), and their settings
# (docs/adr/2026-10-25-a-deploy-copies-each-database-before-migrating.md).
PROFILE_BACKUPS = Path("/var/backups/atlas/profiles")
BACKUP_SETTINGS = Path("/etc/atlas/backups.json")


def profile_socket(name: str, sockets: Path = PROFILE_SOCKETS) -> Path:
    """Where profile `name`'s `atlas serve` listens: its own directory, which only it and the
    gateway can enter."""
    return sockets / name / "serve.sock"


def profile_atlas_home(name: str, homes: Path = PROFILE_HOMES) -> Path:
    """Profile `name`'s ATLAS_HOME on the server, as its units are given it."""
    return homes / name / ".atlas"


def message_files_dir(home: Path | None = None) -> Path:
    """message_files/: the files the user sent with chat messages (`atlas.store.message_files`)."""
    return (home or atlas_home()) / "message_files"


def published_dir(home: Path | None = None) -> Path:
    """Immutable cloud result versions retained independently of sessions."""
    return (home or atlas_home()) / "published"


def skills_dir() -> Path:
    """Personal reusable product skills."""
    return atlas_home() / "skills"


def teammates_dir() -> Path:
    """Per-teammate workspace files (private saved skills)."""
    return atlas_home() / "teammates"


def teammate_skills_dir(teammate_id: str) -> Path:
    """Private skills saved specifically for `teammate_id`."""
    return teammates_dir() / teammate_id / "skills"


def skills_state_file() -> Path:
    return skills_dir() / ".disabled.json"


def external_skills_dir(written: str) -> Path:
    """A skill folder config.yaml's `skills: external_dirs:` names: under the user's home folder
    for `~`, as written when absolute, else in the profile's home."""
    named = Path(written).expanduser()
    return named if named.is_absolute() else atlas_home() / named


def checkout_skill_dirs(checkout: str) -> tuple[str, ...]:
    """Where a GitHub checkout at `checkout` on the cloud computer keeps skills: `skills/`,
    Atlas's `.atlas/skills/` and `.agents/skills/`."""
    folder = PurePosixPath(checkout)
    return tuple(str(folder / below) for below in ("skills", ".atlas/skills", ".agents/skills"))


def bundled_skills_dir() -> Path:
    packaged = Path(__file__).parent / "bundled_skills"
    return packaged if packaged.exists() else Path(__file__).parent.parent / "skills"


def cloud_computer_wire_file() -> Path:
    """The cloud computer's wire as its service publishes it (`cloud_computer/wire.json`): what each
    of its routes is and the shapes it speaks. Packaged beside the engine in a wheel, else beside
    the service in the checkout or the release, which ships both."""
    packaged = Path(__file__).parent / "cloud_computer_wire.json"
    return (
        packaged if packaged.exists() else Path(__file__).parent.parent / "cloud_computer/wire.json"
    )


def skill_admissions_file() -> Path:
    """The bundled skill packages' security scan results, by the exact bytes and scanner that made
    each, kept so a new engine doesn't scan the whole bundled tree again."""
    return atlas_home() / ".skill-admissions.json"


def old_project_skills_dir() -> Path:
    """The cache of Projects' skills before Projects were dropped, deleted once their skills are
    the user's own (`atlas.tools.moving_in`)."""
    return atlas_home() / "project_skills"


def checkout_skills_dir() -> Path:
    """Read-only cached skill packages from tasks' GitHub checkouts; authorization always comes
    from the task that made the checkout."""
    return atlas_home() / "checkout_skills"


def document_worker_lock() -> Path:
    """Serialize document workers across serve and worker processes in one Profile."""
    return atlas_home() / ".document-worker.lock"


def atlas_folder_lock(provider: str, account: str) -> Path:
    """Serialize finding or making an account's Atlas folder across serve and worker processes in
    one Profile, one lock an account, named by its digest."""
    digest = hashlib.sha256(f"{provider}:{account}".encode()).hexdigest()[:16]
    return atlas_home() / f".atlas-folder-{digest}.lock"


def research_cursor_key() -> Path:
    """Profile-local cursor signing secret, unrelated to provider keys."""
    return credentials_dir() / "research-cursors.key"


def request_key_secret() -> Path:
    """credentials/request-keys.key: the profile's secret that keys each request key's
    fingerprint (`api/request_keys.fingerprint`), so a guessed request can't be checked against a
    stored one without it."""
    return credentials_dir() / "request-keys.key"


def canvas_compiler() -> tuple[Path, Path]:
    """The Canvas compiler and the kit it checks against: a release's `canvas/` (bundled with
    TypeScript, scripts/release.py), else the desktop's sources beside its node_modules."""
    root = Path(__file__).parent.parent
    packaged = root / "canvas"
    if (packaged / "compile.mjs").exists():
        return packaged / "compile.mjs", packaged / "kit"
    return root / "desktop" / "canvas" / "compile.mjs", root / "desktop" / "src" / "canvas" / "kit"


def canvas_runtime() -> Path:
    """The kit's runtime a Canvas's page carries (`bun run canvas:build`): a release's
    `canvas/runtime.js`, else the desktop's build of it."""
    root = Path(__file__).parent.parent
    packaged = root / "canvas" / "runtime.js"
    return packaged if packaged.exists() else root / "desktop" / "out" / "canvas" / "runtime.js"


def mounted_documents() -> Path:
    """Where a Self-hosted Atlas with no desktop of its own (Docker) finds the user's documents,
    which its own Device reads beside the home folder's Desktop, Documents and Downloads
    (`atlas.devices.local_folders`): $ATLAS_DOCUMENTS when set (the image's `/documents`, a mount
    of its own outside the volume), otherwise `documents` in the profile's home."""
    named = os.environ.get("ATLAS_DOCUMENTS")
    return Path(named) if named else atlas_home() / "documents"


def in_docker() -> bool:
    """Whether this engine runs in Atlas's Docker image, which sets $ATLAS_IN_DOCKER: there its
    profile lives in the container's volume, which the user changes from another container."""
    return bool(os.environ.get("ATLAS_IN_DOCKER"))
