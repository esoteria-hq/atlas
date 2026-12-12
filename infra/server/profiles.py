"""What profilectl and the builder do to a profile on the server, as root: make it (its Linux user,
home, socket, database, token, cloud computer and units), stop and start it, migrate, compact and
restart it, sign its computers out (`sign_out`), and delete it
(docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md).

Anything inside a profile's home is done by `atlas` commands run as that profile's user, so profile
paths stay in `atlas.paths`. Profile API and worker units run together. The machine broker owns
each profile's cloud computer; a profile-unit drop-in admits only that computer's private address.
A step that fails raises `ProfileError`; `delete` takes apart whatever a failed `make` left. The
builder reads straight from a profile's database, read-only: what keeps its model from being
called (`model_problem`), what its model calls and pictures cost (`model_spend`), and what its
user told Esoteria and how a guest used Atlas (`ServerHands.feedback`, `guest_use`); and whether
its config.yaml says its Model allowance is used up, which the profile's user writes. It tells a
guest's profile of their week through `atlas guest-week` (`mark_guest`).
"""

import grp
import http.client
import json
import os
import pwd
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from ipaddress import ip_address
from pathlib import Path
from typing import Any, NoReturn, cast
from urllib.parse import urlsplit

import backups

from atlas import config, paths
from atlas.builder.builder import Disk, ModelProblem
from atlas.gateway.accounts import Accounts
from atlas.gateway.registry import PROFILE_NAME
from atlas.store import guest_feedback, model_holds, model_spend
from atlas.store.guest_feedback import GuestUse
from atlas.user_feedback import Said

TMPFILES = Path("/etc/tmpfiles.d")
UNITS = Path("/etc/systemd/system")
ATLAS = Path("/opt/atlas/current/.venv/bin/atlas")


class ProfileError(Exception):
    """A step on a profile failed; the message says which and what to do."""


@dataclass(frozen=True)
class Profile:
    """One user's profile, by a name already checked to be a safe Linux user name."""

    name: str

    @classmethod
    def named(cls, name: str) -> "Profile":
        if not PROFILE_NAME.fullmatch(name):
            die(f"{name!r}: use a lowercase letter, then letters, digits or dashes (26 at most)")
        return cls(name)

    @property
    def user(self) -> str:
        return f"atlas-{self.name}"

    @property
    def home(self) -> Path:
        return paths.PROFILE_HOMES / self.name

    @property
    def atlas_home(self) -> Path:
        return paths.profile_atlas_home(self.name, paths.PROFILE_HOMES)

    @property
    def unit(self) -> str:
        return f"atlas-serve@{self.name}.service"

    @property
    def units(self) -> tuple[str, str]:
        """The API, then the worker."""
        return self.unit, f"atlas-worker@{self.name}.service"

    @property
    def socket_dir(self) -> Path:
        return paths.profile_socket(self.name).parent

    @property
    def tmpfiles(self) -> Path:
        return TMPFILES / f"{self.user}.conf"

    @property
    def unit_drop_ins(self) -> Path:
        return UNITS / f"{self.unit}.d"

    def registered(self) -> bool:
        return self.name in read_registry()["profiles"]

    def has_shared_key(self) -> bool:
        """Whether the key this profile was set up with before Devices still reaches it."""
        return "token_sha256" in read_registry()["profiles"].get(self.name, {})

    def has_user(self) -> bool:
        """Whether this profile's own Linux user exists: `atlas-<name>` with the profile's home.
        The gateway's user, atlas-gateway, is named like one and has none (/nonexistent)."""
        try:
            return pwd.getpwnam(self.user).pw_dir == str(self.home)
        except KeyError:
            return False

    def user_name_taken(self) -> bool:
        """Whether any Linux user, a profile's or not, is named `atlas-<name>`."""
        try:
            pwd.getpwnam(self.user)
        except KeyError:
            return False
        return True


def exists(profile: Profile) -> bool:
    return profile.registered() or profile.user_name_taken() or profile.home.exists()


def make(profile: Profile) -> None:
    """The profile, its cloud computer and its token, which only the gateway holds; running."""
    if exists(profile):
        die(f"profile {profile.name} already exists")
    token = secrets.token_hex(32)
    run(
        "useradd", "--system", "--user-group", "--no-create-home", "--home-dir", str(profile.home),
        "--shell", "/usr/sbin/nologin", profile.user,
    )  # fmt: skip
    account = pwd.getpwnam(profile.user)
    profile.home.mkdir(mode=0o700)
    os.chown(profile.home, account.pw_uid, account.pw_gid)
    _create_socket_directory(profile)
    as_profile(profile, "migrate")
    copy_langfuse_address(profile)
    as_profile(profile, "token", "set", stdin=token)
    if (why := _give_cloud_computer(profile)) is not None:
        # On stderr: `create --json` prints only the JSON on stdout.
        print(f"No cloud computer for {profile.name}: {why}", file=sys.stderr)
    with open_accounts() as accounts:
        accounts.set_profile_token(profile.name, token)
    register(profile)
    run("systemctl", "enable", "--now", *profile.units)
    wait_until_reachable(profile, token)


def delete(profile: Profile, *, purge: bool) -> None:
    # A profile whose create failed midway can be deleted too.
    if not (profile.registered() or profile.has_user() or profile.home.exists()):
        die(f"no profile named {profile.name!r}")
    # Out of the registry first, so no request lands halfway through the removal.
    registry = read_registry()
    registry["profiles"].pop(profile.name, None)
    with open_accounts() as accounts:
        held = accounts.account_of_profile(profile.name)
        accounts.forget_profile(profile.name)
        if held is not None:
            # Deleted on purpose: its Plan ends too, or the builder would make it a new profile.
            accounts.plans.end_now(held.id)
            if held.email is None:
                accounts.forget(held.id)  # made by hand for this profile, nobody's sign-in
    registry["linear_events"] = {
        route: binding
        for route, binding in registry.get("linear_events", {}).items()
        if binding.get("profile") != profile.name
    }
    registry["slack_events"] = {
        route: kept
        for route, targets in registry.get("slack_events", {}).items()
        if (kept := [target for target in targets if target.get("profile") != profile.name])
    }
    registry["source_events"] = {
        provider: {
            route: binding
            for route, binding in routes.items()
            if binding.get("profile") != profile.name
        }
        for provider, routes in registry.get("source_events", {}).items()
    }
    # The accounts the route broker verified for it behind the shared Gmail and Linear doors.
    for door in registry.get("shared_events", {}).values():
        accounts = door.get("accounts", {})
        for account, entry in list(accounts.items()):
            if isinstance(entry, list):
                others: list[dict[str, Any]] = [
                    one
                    for one in cast(list[dict[str, Any]], entry)
                    if one.get("profile") != profile.name
                ]
                if others:
                    accounts[account] = others
                else:
                    del accounts[account]
            elif entry.get("profile") == profile.name:
                del accounts[account]
    write_registry(registry)
    run("systemctl", "disable", "--now", *profile.units)
    if profile.has_user() and (profile.home / ".atlas" / "atlas.db").exists():
        as_profile(profile, "retire")
    _delete_cloud_computer(profile)
    profile.tmpfiles.unlink(missing_ok=True)
    shutil.rmtree(profile.socket_dir, ignore_errors=True)
    if profile.has_user():
        run("userdel", profile.user)
    backed_up = paths.PROFILE_BACKUPS / profile.name
    if purge:
        shutil.rmtree(profile.home, ignore_errors=True)
        shutil.rmtree(backed_up, ignore_errors=True)
        print(f"Profile {profile.name} and its data are deleted.")
        return
    # Root-owned and out of the profiles directory: a later profile may reuse the old uid, and
    # its name, so its backups go too.
    paths.DELETED_HOMES.mkdir(mode=0o700, exist_ok=True)
    kept = paths.DELETED_HOMES / f"{profile.name}-{time.strftime('%Y%m%d-%H%M%S')}"
    if profile.home.exists():
        profile.home.rename(kept)
        run("chown", "-R", "root:root", str(kept))
    if backed_up.exists():
        shutil.move(backed_up, kept.with_name(f"{kept.name}-backups"))
    print(f"Profile {profile.name} is deleted; its data is kept in {kept}.")


def give_cloud_computer(profile: Profile) -> None:
    """A profile made before this server had cloud computers gets its own, then restarts to reach
    it; a stopped (Locked) profile stays stopped and reaches it when it starts again."""
    if not profile.registered():
        die(f"no profile {profile.name}")
    if (profile.unit_drop_ins / "cloud-computer.conf").exists():
        die(f"{profile.name} already has a cloud computer")
    if (why := _give_cloud_computer(profile)) is not None:
        die(f"no cloud computer for {profile.name}: {why}")
    run("systemctl", "try-restart", *profile.units)


# Where the server keeps Esoteria's Langfuse address for profiles created later.
LANGFUSE_RECORD = Path("/etc/atlas/langfuse.json")


def set_langfuse_address(address: str) -> None:
    """Make `address` Esoteria's Langfuse for the whole server: kept as its record, for profiles
    made later, and written into every profile's config.yaml now."""
    if not re.fullmatch(r"https?://[A-Za-z0-9.\-\[\]:]+/?", address):
        die(f"{address!r} isn't an address such as http://10.0.1.23:3000")
    LANGFUSE_RECORD.write_text(json.dumps({"address": address}))
    _let_workers_reach(address)
    for profile in registered_profiles():
        copy_langfuse_address(profile)


# Every worker's drop-in naming the one private address it may reach.
WORKERS_LANGFUSE = UNITS / "atlas-worker@.service.d" / "langfuse.conf"


def _let_workers_reach(address: str) -> None:
    """A profile's units may reach no private address (`IPAddressDeny`), and Langfuse is at one:
    every worker, which alone copies Traces, is allowed that one address and restarted to have
    it. An address by name is public and needs nothing, so the drop-in goes."""
    host = urlsplit(address).hostname or ""
    try:
        allowed = str(ip_address(host))
    except ValueError:
        WORKERS_LANGFUSE.unlink(missing_ok=True)
    else:
        WORKERS_LANGFUSE.parent.mkdir(exist_ok=True)
        WORKERS_LANGFUSE.write_text(
            "# Esoteria's Langfuse, the one private address a worker may reach: it copies Traces"
            f" there\n# (profilectl langfuse-address).\n[Service]\nIPAddressAllow={allowed}\n"
        )
    run("systemctl", "daemon-reload")
    run("systemctl", "try-restart", "atlas-worker@*.service")


def copy_langfuse_address(profile: Profile) -> None:
    """Write the server's Langfuse address into the profile's config.yaml, as its user; nothing
    when the server has none yet."""
    if not LANGFUSE_RECORD.is_file():
        return
    address = json.loads(LANGFUSE_RECORD.read_text())["address"]
    as_profile(profile, "langfuse", "set-address", address)


def read_challenges(profile: Profile) -> None:
    """Print the profile's cloud computer's challenge counts by day, site, kind and route
    (`atlas cloud-computer challenges`, as the profile's user, so its machine broker answers for
    its own machine): a plain line, never a wake, when it has none or it is asleep."""
    if not profile.registered():
        die(f"no profile {profile.name}")
    as_profile(profile, "cloud-computer", "challenges")


def _give_cloud_computer(profile: Profile) -> str | None:
    """Have the broker make the profile's cloud computer, give the profile its address and key,
    and let the profile's unit reach that machine. Skipped on a server whose broker isn't set up
    for AWS, returning why."""
    profile.unit_drop_ins.mkdir(exist_ok=True)
    pending = profile.unit_drop_ins / "cloud-computer.pending"
    pending.write_text(
        "Cloud provisioning may have allocated a machine; broker deletion is required.\n"
    )
    made = ask_broker({"op": "create", "profile": profile.name})
    if made is None or made.get("not_set_up"):
        pending.unlink(missing_ok=True)
        return "no machine broker runs here" if made is None else str(made["error"])
    if "error" in made:
        die(f"the machine broker couldn't make {profile.name}'s cloud computer: {made['error']}")
    address = str(made["address"])
    as_profile(profile, "cloud-computer", "set", address, stdin=str(made["key"]))
    profile.unit_drop_ins.mkdir(exist_ok=True)
    (profile.unit_drop_ins / "cloud-computer.conf").write_text(
        "# Written by profilectl: the profile reaches its own cloud computer and no other.\n"
        f"[Service]\nIPAddressAllow={urlsplit(address).hostname}/32\n"
    )
    run("systemctl", "daemon-reload")
    return None


def _delete_cloud_computer(profile: Profile) -> None:
    """The profile's cloud computer and its disks go with it."""
    deleted = ask_broker({"op": "delete", "profile": profile.name})
    has_computer = any(
        (profile.unit_drop_ins / name).exists()
        for name in ("cloud-computer.conf", "cloud-computer.pending")
    )
    if has_computer and (deleted is None or deleted.get("not_set_up")):
        die(
            "machine broker unavailable: cloud deletion is pending; restart it and run delete again"
        )
    if deleted is not None and "error" in deleted and not deleted.get("not_set_up"):
        die(
            f"the machine broker couldn't delete {profile.name}'s cloud computer: "
            f"{deleted['error']} (run delete again)"
        )
    shutil.rmtree(profile.unit_drop_ins, ignore_errors=True)


def ask_broker(request: dict[str, Any]) -> dict[str, Any] | None:
    """The machine broker's answer, asked as root; None when no broker runs on this server."""
    if not paths.MACHINE_BROKER_SOCKET.exists():
        return None
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        # Creating a machine waits on AWS.
        connection.settimeout(120)
        connection.connect(str(paths.MACHINE_BROKER_SOCKET))
        connection.sendall(json.dumps(request).encode() + b"\n")
        answer = connection.makefile("rb").readline()
    return cast(dict[str, Any], json.loads(answer))


def _create_socket_directory(profile: Profile) -> None:
    # Now and at every boot; setgid atlas-gateway 2750: only it and the gateway reach the socket.
    profile.tmpfiles.write_text(f"d {profile.socket_dir} 2750 {profile.user} atlas-gateway -\n")
    run("systemd-tmpfiles", "--create", str(profile.tmpfiles))


def as_profile(
    profile: Profile,
    *args: str,
    stdin: str | None = None,
    server_keys: bool = False,
    to_stderr: bool = False,
) -> None:
    """`atlas <args>` as the profile's user in its home, with nothing of root's environment. With
    `server_keys`, through systemd as its engine runs (`engine_unit`), with the key file its
    units get (`paths.SERVER_KEYS`, which systemd reads as root, so no key is on a command line),
    for a command that needs the providers and models the live engine has; otherwise with no
    keys. With `to_stderr`, what it prints goes to profilectl's stderr, leaving its stdout to
    profilectl's own answer."""
    home = (f"HOME={profile.home}", f"ATLAS_HOME={profile.atlas_home}", "PATH=/usr/bin:/bin")
    command = (
        [
            "systemd-run", "--wait", "--pipe", "--collect", "--quiet", f"--uid={profile.user}",
            f"--gid={profile.user}", f"--working-directory={profile.home}",
            f"--property=EnvironmentFile={paths.SERVER_KEYS}", "--property=UMask=0077",
            *engine_unit(profile), *(f"--setenv={each}" for each in home), "--",
        ]
        if server_keys
        else ["runuser", "-u", profile.user, "--", "env", "-i", *home]
    )  # fmt: skip
    subprocess.run(
        [*command, str(ATLAS), *args],
        input=None if stdin is None else stdin + "\n",
        stdout=sys.stderr if to_stderr else None,
        text=True,
        cwd=profile.home,
        check=True,
    )  # fmt: skip


def engine_unit(profile: Profile) -> list[str]:
    """`systemd-run`'s options for the profile's API unit's slice (its memory cap) and sandbox,
    as `systemd/atlas-serve@.service` sets them, with the address its cloud computer drop-in
    allows: an `atlas` command run with these sees, reaches and holds what its engine would."""
    sockets = paths.PROFILE_SOCKETS
    sandbox = [
        "NoNewPrivileges=yes", "ProtectSystem=strict", "ProtectHome=yes",
        f"TemporaryFileSystem={paths.PROFILE_HOMES}:ro {sockets}:ro",
        f"BindPaths={profile.home} {profile.socket_dir}",
        f"ReadWritePaths={profile.home} {profile.socket_dir}",
        f"InaccessiblePaths={paths.SERVER_KEYS.parent}", "PrivateTmp=yes", "PrivateDevices=yes",
        "ProtectProc=invisible", "ProtectKernelTunables=yes", "ProtectKernelModules=yes",
        "ProtectKernelLogs=yes", "ProtectControlGroups=yes", "ProtectClock=yes",
        "ProtectHostname=yes", "RestrictSUIDSGID=yes", "RestrictNamespaces=yes",
        "RestrictRealtime=yes", "LockPersonality=yes",
        "RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX",
        "IPAddressDeny=169.254.0.0/16 fd00:ec2::254/128 100.64.0.0/10 fd7a:115c:a1e0::/48 "
        "10.0.0.0/8 172.16.0.0/12 192.168.0.0/16",
    ]  # fmt: skip
    drop_in = profile.unit_drop_ins / "cloud-computer.conf"
    if drop_in.is_file():
        lines = drop_in.read_text().splitlines()
        sandbox += [line for line in lines if line.startswith("IPAddressAllow=")]
    return [f"--slice=atlas-{profile.name}.slice", *(f"--property={each}" for each in sandbox)]


def migrate(profile: Profile, *, copy_for: str | None) -> None:
    """The profile's database brought up to date by its own `atlas migrate` while it runs.

    With `copy_for`, the release a deploy is installing, the database is first copied beside
    itself for that release (`backups.take_pre_release_copy`); no copy, no migration. A migration
    that fails then stops the profile and puts the copy back, so no engine of either release runs
    on a half-migrated database
    (docs/adr/2026-10-25-a-deploy-copies-each-database-before-migrating.md).
    """
    database = paths.database(profile.atlas_home)
    copy = None
    if copy_for is not None and database.exists():
        try:
            copy = backups.take_pre_release_copy(database, copy_for)
        except (backups.BackupError, OSError, sqlite3.Error) as failed:
            die(
                f"{profile.name}'s database couldn't be copied before migrating, so it "
                f"wasn't migrated: {failed}"
            )
    try:
        as_profile(profile, "migrate")
    except subprocess.CalledProcessError:
        if copy is None:
            die(f"migrating {profile.name}'s database failed")
        run("systemctl", "stop", *profile.units)
        backups.restore_database(copy, database)
        die(
            f"migrating {profile.name}'s database for release {copy_for} failed (its error is "
            f"above); {profile.name} is stopped and its database is back as it was before, from "
            f"{copy}. Nothing more is migrated: the deploy stops here."
        )


def compact(profile: Profile) -> None:
    """The profile's database rebuilt to give its free pages back (`atlas compact`), its API and
    worker stopped meanwhile and started again after if they were running; nothing changes when
    the disk has no room for the copy
    (docs/adr/2026-11-05-atlas-own-finished-work-goes-after-30-days.md)."""
    with stopped(profile):
        as_profile(profile, "compact")


class NotSignedOut(ProfileError):
    """Signing a profile's computers out stopped partway; the message says where and what that
    left."""


def sign_out(profile: Profile) -> str:
    """Every computer of the profile signed out, whether it runs or not: a new token set in the
    profile first (the old one stops at once, the new one works once the gateway holds it), then
    the gateway's, then every Device of its Account and the shared key signed out. Returns the new
    token. Raises NotSignedOut naming the part that failed and what it left."""
    token = secrets.token_hex(32)
    part, left = "setting the profile's new token", "every computer it had is still signed in"
    try:
        as_profile(profile, "token", "set", stdin=token)
        part, left = "setting the gateway's new token", "no computer reaches the profile"
        with open_accounts() as accounts:
            accounts.set_profile_token(profile.name, token)
            part, left = "signing out its Devices and shared key", "some may still be signed in"
            account = accounts.account_of_profile(profile.name)
            if account is not None:
                accounts.sign_out_every(account.id)
        register(profile)
    except (subprocess.CalledProcessError, OSError, sqlite3.Error) as failed:
        raise NotSignedOut(
            f"signing {profile.name}'s computers out failed at {part} ({failed}), so {left}"
        ) from failed
    return token


def rotate_token(profile: Profile) -> None:
    """Every computer of the profile signed out (`sign_out`); then, when its API runs, until it
    answers with the new token. A stopped profile isn't waited for."""
    token = sign_out(profile)
    if profile.unit in running_units(profile):
        wait_until_reachable(profile, token)


def running_units(profile: Profile) -> list[str]:
    """The profile's units that are running, or starting again after a crash (`activating`)."""
    states = subprocess.run(
        ["systemctl", "is-active", *profile.units], capture_output=True, text=True, check=False
    ).stdout.split()
    return [
        unit
        for unit, state in zip(profile.units, states, strict=False)
        if state in ("active", "activating", "reloading")
    ]


class NotStartedAgain(ProfileError):
    """The work done with the profile `stopped`, the units that were running didn't start again."""


@contextmanager
def stopped(profile: Profile) -> Generator[list[str]]:
    """Every unit of the profile stopped meanwhile, one restarting after a crash too, and those
    that were running or restarting (given to the work) started again after, however it ends.
    Stopping them failing raises ProfileError, the work not run, once any it stopped are started
    again. Starting them failing raises NotStartedAgain when the work ended well, else ProfileError
    saying so after the error the work raised."""
    running = running_units(profile)
    try:
        run("systemctl", "stop", *profile.units)
    except subprocess.CalledProcessError as not_stopped:
        refused = ProfileError(f"`{_said(not_stopped)}` failed, so nothing was changed")
        still = running_units(profile)
        _start_again([unit for unit in running if unit not in still], refused)
        raise refused from not_stopped
    try:
        yield running
    except BaseException as failed:
        _start_again(running, failed)
        raise
    _start_again(running, None)


def _start_again(units: list[str], failed: BaseException | None) -> None:
    if not units:
        return
    try:
        run("systemctl", "start", *units)
    except subprocess.CalledProcessError as not_started:
        said = f"`{_said(not_started)}` failed, so {', '.join(units)} stay stopped"
        if failed is None:
            raise NotStartedAgain(said) from not_started
        raise ProfileError(f"{failed}; then {said}") from failed


def _said(failed: subprocess.CalledProcessError) -> str:
    """The command that failed, as typed."""
    return " ".join(map(str, failed.cmd))


def restore_databases(release: str, *, taken_since: float | None) -> list[Profile]:
    """Each profile's database put back to the copy a deploy of `release` took before migrating
    it (only copies taken at or after `taken_since`, when given), the profile stopped first;
    returns the profiles put back. Whatever the profile wrote since that copy is lost."""
    restored: list[Profile] = []
    for profile in registered_profiles():
        database = paths.database(profile.atlas_home)
        copy = backups.pre_release_copy(database, release)
        if not copy.is_file() or (taken_since is not None and copy.stat().st_mtime < taken_since):
            continue
        run("systemctl", "stop", *profile.units)
        backups.restore_database(copy, database)
        restored.append(profile)
    return restored


def registered_profiles() -> list[Profile]:
    return [Profile(name) for name in sorted(read_registry()["profiles"])]


def read_registry() -> dict[str, Any]:
    try:
        document = cast(dict[str, Any], json.loads(paths.GATEWAY_REGISTRY.read_text()))
    except FileNotFoundError:
        document = {}
    document.setdefault("profiles", {})
    return document


def register(profile: Profile) -> None:
    """The profile in the registry with no shared key: only its Devices reach it."""
    registry = read_registry()
    registry["profiles"][profile.name] = {}
    write_registry(registry)


@contextmanager
def open_accounts() -> Generator[Accounts]:
    # Group-writable in the setgid atlas-gateway directory: root's new files stay the gateway's.
    previous = os.umask(0o007)
    try:
        _gateway_writable(paths.GATEWAY_ACCOUNTS)
        accounts = Accounts(paths.GATEWAY_ACCOUNTS)
        try:
            yield accounts
        finally:
            accounts.close()
    finally:
        os.umask(previous)


def _gateway_writable(store: Path) -> None:
    """The store and its WAL files 0660 before SQLite opens them: SQLite makes a new file 0644,
    which no umask widens, and a store root left 0640 refuses every sign-in at the website."""
    os.close(os.open(store, os.O_CREAT | os.O_WRONLY, 0o660))
    for path in (store, store.with_name(f"{store.name}-wal"), store.with_name(f"{store.name}-shm")):
        if path.exists():
            os.chmod(path, 0o660)


def write_registry(registry: dict[str, Any]) -> None:
    # Atomically: the gateway may read it at any moment, so avoid torn reads.
    staged = paths.GATEWAY_REGISTRY.with_name(paths.GATEWAY_REGISTRY.name + ".next")
    fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
    with os.fdopen(fd, "w") as file:
        os.fchown(file.fileno(), 0, grp.getgrnam("atlas-gateway").gr_gid)
        json.dump(registry, file, indent=2, sort_keys=True)
        file.flush()
        os.fsync(file.fileno())
    os.replace(staged, paths.GATEWAY_REGISTRY)


START_WAIT = 120


def wait_until_reachable(profile: Profile, token: str | None = None) -> None:
    """Until the API answers on its socket: 200 with its token, otherwise an auth refusal.
    `START_WAIT` seconds: a large profile back after days stopped took 28 s to listen and began
    its catch-up runs at once, and missed 30 s (2026-11-07), failing a deploy that was fine."""
    deadline = time.monotonic() + START_WAIT
    status: int | str = "no answer"
    while time.monotonic() < deadline:
        try:
            connection = _UnixHTTPConnection(paths.profile_socket(profile.name))
            headers = {"Authorization": f"Bearer {token}"} if token else {}
            connection.request("GET", "/health", headers=headers)
            status = connection.getresponse().status
            connection.close()
            if status == (200 if token else 401):
                return
        except OSError as error:
            status = str(error)
        time.sleep(0.5)
    die(f"profile {profile.name} doesn't answer on its socket ({status})")


class _UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, path: Path) -> None:
        super().__init__("gateway", timeout=5)
        self._path = path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(5)
        self.sock.connect(str(self._path))


def run(*command: str) -> None:
    subprocess.run(command, check=True)


def die(message: str) -> NoReturn:
    raise ProfileError(message)


def stop(profile: Profile) -> None:
    """A Locked profile: its API and worker stopped, its cloud computer asleep, everything kept."""
    run("systemctl", "disable", "--now", *profile.units)
    slept = ask_broker({"op": "sleep", "profile": profile.name})
    if slept is not None and "error" in slept and not slept.get("not_set_up"):
        die(
            f"the machine broker couldn't put {profile.name}'s cloud computer to sleep: "
            f"{slept['error']}"
        )


def start(profile: Profile) -> None:
    """An unlocked profile running again; its cloud computer wakes when the profile next uses it."""
    run("systemctl", "enable", "--now", *profile.units)


def restart(every: list[Profile]) -> None:
    """Enable every profile and stop them together, so shutdown waits overlap. Start and check
    each in turn so cold skill scans don't compete. Try every profile before reporting failures."""
    if not every:
        return
    for profile in every:
        run("systemctl", "enable", *profile.units)
    failures: list[str] = []
    try:
        run("systemctl", "stop", *(unit for profile in every for unit in profile.units))
    except subprocess.CalledProcessError as error:
        failures.append(f"Stopping profiles: {error}")
    for profile in every:
        try:
            run("systemctl", "start", *profile.units)
            wait_until_reachable(profile)
        except (ProfileError, subprocess.CalledProcessError) as error:
            failures.append(f"{profile.name}: {error}")
    if failures:
        die("Profiles couldn't restart: " + "; ".join(failures))


class ServerHands:
    """The builder's hands (`atlas.builder.builder.Hands`): these steps, by profile name."""

    def taken(self, name: str) -> bool:
        return exists(Profile(name))

    def make(self, name: str) -> None:
        make(Profile.named(name))

    def unmake(self, name: str) -> None:
        profile = Profile(name)
        if exists(profile):
            delete(profile, purge=True)

    def stop(self, name: str) -> None:
        stop(Profile(name))

    def start(self, name: str) -> None:
        start(Profile(name))

    def model_problem(self, name: str) -> ModelProblem | None:
        return model_problem(Profile(name))

    def model_spend(self, name: str, since: float) -> float:
        database = paths.database(Profile(name).atlas_home)
        if not database.exists():
            return 0.0
        uri = f"{database.as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=5)) as reading:
            return model_spend.spent_since(reading, since)

    def allowance_used_up(self, name: str) -> bool:
        return config.model_allowance_used_up(paths.config_file(Profile(name).atlas_home))

    def set_allowance_used_up(self, name: str, *, used_up: bool) -> None:
        as_profile(Profile(name), "model-allowance", "used-up" if used_up else "lifted")

    def mark_guest(self, name: str, started_at: float, paid_at: float | None) -> None:
        paid = ["--paid-at", str(paid_at)] if paid_at is not None else []
        as_profile(Profile(name), "guest-week", str(started_at), *paid)

    def feedback(self, name: str) -> list[Said]:
        with _reading(Profile(name)) as reading:
            return [] if reading is None else guest_feedback.said(reading)

    def guest_use(self, name: str) -> GuestUse:
        with _reading(Profile(name)) as reading:
            return GuestUse(False, None) if reading is None else guest_feedback.use(reading)

    def root_disk(self) -> Disk:
        found = shutil.disk_usage("/")
        return Disk(used=found.used, free=found.free)


# Fallback when a profile database holds a model hold with an empty cause string.
_UNRECORDED = "a cause this profile's release didn't record (its log names the key or account)"


def model_problem(profile: Profile) -> ModelProblem | None:
    """What the profile's database says keeps its model from being called (`model_holds`), read
    as root without migrating or writing it; None while it works or it has no database. Raises
    `sqlite3.Error` when the database can't be read (busy past the wait, not yet migrated)."""
    database = paths.database(profile.atlas_home)
    if not database.exists():
        return None
    with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True, timeout=5)) as reading:
        found = model_holds.problem(reading)
        if found is None:
            return None
        return ModelProblem(found.cause or _UNRECORDED, held=model_holds.held(reading))


@contextmanager
def _reading(profile: Profile) -> Generator[sqlite3.Connection | None]:
    """The profile's database opened read-only as root, without migrating or writing it; None
    when it has none. Raises `sqlite3.Error` when it can't be read."""
    database = paths.database(profile.atlas_home)
    if not database.exists():
        yield None
        return
    with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True, timeout=5)) as reading:
        yield reading
