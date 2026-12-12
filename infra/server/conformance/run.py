"""Proves a server's profiles are isolated, from outside, on the real machine. Run as root.

  run.py --create   on a fresh server (CI): creates profiles alice, bob and carol, checks all
  run.py            read-only, against the profiles already there (the smoke check after a deploy)

Standard library only, so it runs with the system Python and derives every name and path itself
rather than trusting the code it checks. Probes run as a profile's bare Linux user and inside its
service's own sandbox (`nsenter` into the unit's mount namespace), so they see what the profile's
code would see. Each check prints `ok` or `FAIL`; any failure exits 1.
"""

import argparse
import grp
import json
import os
import pwd
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from ipaddress import ip_address, ip_network
from pathlib import Path
from typing import Any

from caddy import Caddy
from locked import ACCOUNTS_DB
from locked import checks as _locked_checks
from locked import locked_profiles as _locked_profiles
from probes import Failed
from probes import environ as _environ
from probes import expect as _expect
from probes import main_pid as _main_pid
from probes import probe as _probe
from probes import run as _run
from probes import socket_status as _socket_status
from probes import unit_property as _unit_property
from probes import user_exists as _user_exists
from profilectl_commands import checks as _profilectl_command_checks
from restore_drill import checks as _restore_drill_checks
from route_broker import SOCKET as ROUTE_BROKER_SOCKET
from route_broker import checks as _route_broker_checks
from units import CONFORMANCE_KEY
from units import checks as _unit_checks

ETC = Path("/etc/atlas")
PROFILE_HOMES = Path("/srv/atlas/profiles")
DELETED_HOMES = Path("/srv/atlas/deleted")
PROFILE_SOCKETS = Path("/run/atlas")
GATEWAY_SOCKET = Path("/run/atlas-gateway/gateway.sock")
BROKER_SOCKET = Path("/run/atlas-machines/broker.sock")
PROFILECTL = "infra/server/profilectl.py"
# Kept from profiles: the EC2 metadata service (the instance role's credentials), the tailnet, and
# every private address (the cloud computers'), but for the profile's own machine.
PRIVATE_NETWORKS = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
DENIED_NETWORKS = (
    "169.254.0.0/16",
    "fd00:ec2::254/128",
    "100.64.0.0/10",
    "fd7a:115c:a1e0::/48",
    *PRIVATE_NETWORKS,
)
# Slow probes that run while the other checks do.
_ALONGSIDE = ThreadPoolExecutor()

# Run as someone else; prints "allowed", "denied", "missing", "refused", or a JSON listing.
Check = tuple[str, Callable[[], None]]


@dataclass(frozen=True)
class Profile:
    name: str

    @property
    def user(self) -> str:
        return f"atlas-{self.name}"

    @property
    def home(self) -> Path:
        return PROFILE_HOMES / self.name

    @property
    def unit(self) -> str:
        return f"atlas-serve@{self.name}.service"

    @property
    def worker(self) -> str:
        return f"atlas-worker@{self.name}.service"

    @property
    def units(self) -> tuple[str, str]:
        return self.unit, self.worker

    @property
    def slice(self) -> str:
        return f"atlas-{self.name}.slice"

    @property
    def socket(self) -> Path:
        return PROFILE_SOCKETS / self.name / "serve.sock"


def main() -> None:
    parser = argparse.ArgumentParser(description="Prove the server's profiles are isolated.")
    parser.add_argument("--create", action="store_true", help="create the test profiles first")
    parser.add_argument("--quiet", action="store_true", help="print only failures and the tally")
    parser.add_argument("--expected-release", help="full commit each running process must use")
    args = parser.parse_args()
    if os.geteuid() != 0:
        sys.exit("conformance: run as root")
    domain = (ETC / "server-url").read_text().strip().removeprefix("https://")
    caddy = Caddy(domain)
    tokens: dict[str, str] = {}
    if args.create:
        _add_conformance_key()
        for name in ("alice", "bob"):
            tokens[name] = json.loads(_run("profilectl", "create", name, "--json").stdout)["token"]
    registry = json.loads((ETC / "gateway-registry.json").read_text())["profiles"]
    locked = _locked_profiles()
    profiles = [Profile(name) for name in sorted(registry) if name not in locked]
    locked_profiles = [Profile(name) for name in sorted(registry) if name in locked]
    checks = _door_checks(caddy, tokens) + _server_checks()
    for profile in profiles:
        checks += _profile_checks(profile, keys_planted=args.create) + _sandbox_checks(profile)
        checks += _worker_checks(profile, keys_planted=args.create)
        # The real server only, as provision-ec2.sh tells it: CI's (--ci, localhost) has no model
        # key, and its own set-key runs these checks read-only too.
        if domain != "localhost":
            checks.append(_model_key_check(profile))
    for profile in locked_profiles:
        checks += _locked_checks(profile)
    if len(profiles) >= 2:
        checks += _cross_profile_checks(profiles[0], profiles[1])
    if BROKER_SOCKET.exists():
        machines = _machines()
        checks += _broker_checks(profiles)
        for profile in profiles:
            checks += _machine_checks(profile, machines)
    if ROUTE_BROKER_SOCKET.exists() and len(profiles) >= 2:
        checks += _route_broker_checks(profiles[0], profiles[1], create=args.create)
    if args.create:
        checks += _profilectl_checks(caddy) + _lifecycle_checks(caddy, tokens)
        checks += _profilectl_command_checks(caddy)
    release = Path("/opt/atlas/current").resolve()
    expected = args.expected_release or (release / "RELEASE").read_text().strip()
    _expect((release / "RELEASE").read_text().strip(), expected)
    for unit in [
        "atlas-gateway.service",
        "atlas-builder.service",
        *(profile.unit for profile in profiles),
    ]:
        checks.append(
            (
                f"{unit} runs requested release {expected}",
                lambda unit=unit: _running_release(unit, release),
            )
        )
    # A deploy's smoke check (--expected-release) leaves the drill out: a bad backup on disk is no
    # reason to roll a deploy back, and the databases with it. Last, as it restarts the profile it
    # backs up, whose process the release check above reads.
    if profiles and not args.expected_release:
        checks += _restore_drill_checks(profiles[0], create=args.create)
    failures = 0
    for name, run in checks:
        try:
            run()
            if not args.quiet:
                print(f"ok   {name}", flush=True)
        except (Failed, OSError, subprocess.CalledProcessError) as error:
            failures += 1
            print(f"FAIL {name}: {error}", flush=True)
    print(f"{'' if args.quiet else chr(10)}{len(checks) - failures} of {len(checks)} passed")
    sys.exit(1 if failures else 0)


def _door_checks(caddy: Caddy, tokens: dict[str, str]) -> list[Check]:
    def health() -> None:
        _expect(caddy.get("/gateway/health"), (200, b'{"ok":true}'))

    def unknown_token() -> None:
        _expect(caddy.get("/health", "not-a-token")[0], 401)

    def own_profile(name: str) -> Callable[[], None]:
        # The profile checks the token against its own hash, so a 200 means it landed there.
        return lambda: _expect(caddy.get("/health", tokens[name])[0], 200)

    def sign_in_return() -> None:
        # No token: let through, and answered with the expired-link page (nobody started this
        # sign-in), never 401. Which profile answered is proven in-process (tests/gateway).
        # Without profiles this run created (a smoke check, maybe while profiles restart), a
        # made-up one: the gateway answers it with the same page without reaching a profile.
        name = next(iter(tokens), "nobody")
        status, body = caddy.get(f"/oauth/callback?code=x&state=v1.{name}.{'0' * 64}")
        _expect((status, b"This link expired or was already used" in body), (400, True))

    def admin_link() -> None:
        # The same for an admin link nobody made: let through to the profile it names (whose own
        # token check must let it pass too), answered with the expired-link page, never 401.
        name = next(iter(tokens), "nobody")
        status, body = caddy.get(f"/connect/{name}.{'0' * 64}")
        _expect((status, b"This link expired or was already used" in body), (400, True))

    def posted_sign_in_return() -> None:
        # Copper posts its return: sent on, without a token, as the GET every return is.
        state = f"v1.{next(iter(tokens), 'nobody')}.{'0' * 64}"
        posted = caddy.post_form("/oauth/callback", {"code": "x", "state": state})
        _expect(posted, (303, f"/oauth/callback?code=x&state={state}"))

    def client_description() -> None:
        # Caddy names its host on the way in, so the description names the server's own address.
        status, body = caddy.get("/oauth/client.json")
        described: dict[str, object] = json.loads(body) if status == 200 else {}
        public = f"https://{caddy.domain}"
        _expect(
            (status, described.get("client_id"), described.get("redirect_uris")),
            (200, f"{public}/oauth/client.json", [f"{public}/oauth/callback"]),
        )

    def always_https() -> None:
        # The answer to anyone, signed in or not, tells the browser to use https only (HSTS).
        _expect(
            caddy.answer_header("/gateway/health", "Strict-Transport-Security"), "max-age=31536000"
        )

    def linear_event_door() -> None:
        path = "/events/linear/" + "0" * 32
        _expect(caddy.request("POST", path)[0], 404)
        _expect(caddy.get(path)[0], 401)
        _expect(caddy.request("POST", "/events/linear/not-a-route")[0], 401)

    return [
        ("only registered POST Linear routes bypass the bearer door", linear_event_door),
        ("the gateway's health check answers through Caddy without a token", health),
        ("every answer tells the browser to use https only", always_https),
        ("an unknown token is refused through Caddy", unknown_token),
        ("a sign-in's return goes through Caddy without a token", sign_in_return),
        ("an admin link goes through Caddy without a token", admin_link),
        ("a sign-in's return posted back is sent on as a GET", posted_sign_in_return),
        ("Atlas's client description names this server's return address", client_description),
        *[(f"{name}'s token reaches {name}'s own profile", own_profile(name)) for name in tokens],
    ]


def _server_checks() -> list[Check]:
    def key_file_is_roots() -> None:
        info = (ETC / "keys.env").stat()
        _expect((info.st_uid, info.st_mode & 0o777), (0, 0o600))

    def registry_is_the_gateways() -> None:
        info = (ETC / "gateway-registry.json").stat()
        gateway_gid = grp.getgrnam("atlas-gateway").gr_gid
        _expect((info.st_uid, info.st_gid, info.st_mode & 0o777), (0, gateway_gid, 0o640))

    def fleet_ceiling() -> None:
        if _unit_property("atlas.slice", "MemoryMax") in ("infinity", ""):
            raise Failed("atlas.slice has no MemoryMax")

    def journal_capped() -> None:
        config = _run("systemd-analyze", "cat-config", "systemd/journald.conf").stdout
        for setting in ("SystemMaxUse=2G", "MaxRetentionSec=90day", "ForwardToSyslog=no"):
            if setting not in config:
                raise Failed(f"journald has no {setting}")

    def gateway_sees_no_homes() -> None:
        _expect(
            _sandboxed("atlas-gateway.service", "atlas-gateway", "list", Path("/srv/atlas")),
            "denied",
        )

    def gateway_can_look_up_names() -> None:
        # Sign-in reaches Google and Microsoft by name; a nameserver its IPAddressDeny blocks
        # (resolved's stub is 127.0.0.53) must be in its IPAddressAllow.
        unit = "atlas-gateway.service"
        allowed, denied = (
            [ip_network(net) for net in _unit_property(unit, name).split()]
            for name in ("IPAddressAllow", "IPAddressDeny")
        )
        for line in Path("/etc/resolv.conf").read_text().splitlines():
            if not line.startswith("nameserver "):
                continue
            server = ip_address(line.split()[1].split("%")[0])
            if any(server in net for net in denied) and not any(server in n for n in allowed):
                raise Failed(f"the gateway can't reach the nameserver {server}")

    return [
        ("the key file is root's alone (0600)", key_file_is_roots),
        ("the registry is readable by root and the gateway only (0640)", registry_is_the_gateways),
        ("all profiles together have a memory ceiling", fleet_ceiling),
        ("the system log is capped in size and age, and kept once", journal_capped),
        (
            "Caddy can open the gateway's socket",
            _bare("caddy", "connect", GATEWAY_SOCKET, "allowed"),
        ),
        ("inside the gateway's sandbox the profile homes are hidden", gateway_sees_no_homes),
        ("the gateway can look up Google's and Microsoft's names", gateway_can_look_up_names),
    ]


def _profile_checks(profile: Profile, *, keys_planted: bool) -> list[Check]:
    def answers() -> None:
        # No token, so a running profile answers 401: up, and still checking tokens.
        _expect(_socket_status(profile.socket), 401)

    def documents() -> None:
        # A profile that doesn't answer can't render; probing it would wait out each conversion.
        _expect(_socket_status(profile.socket), 401)
        account = pwd.getpwnam(profile.user)
        code = (Path(__file__).parent / "documents.py").read_text()
        result = _run(
            "nsenter",
            f"--target={_main_pid(profile.unit)}",
            "--mount",
            "--wd=/",
            f"--setuid={account.pw_uid}",
            f"--setgid={account.pw_gid}",
            "--",
            "env",
            f"ATLAS_HOME={profile.home}/.atlas",
            "/opt/atlas/current/.venv/bin/python",
            "-c",
            code,
            check=False,
        )
        if result.returncode:
            raise Failed("Document runtime conformance failed: " + result.stderr[-2000:])

    # Eight conversions take a profile about 17 seconds, so every profile's run starts now, side by
    # side, and its check waits for its own.
    rendered = _ALONGSIDE.submit(documents)
    return [
        (f"{profile.name} renders, calculates and converts documents", rendered.result),
        (f"{profile.name} answers on its own socket", answers),
        *_unit_checks(profile, profile.unit, "service", keys_planted=keys_planted),
    ]


def _model_key_check(profile: Profile) -> Check:
    """The profile's worker has the key of the API its configured model runs on, as its own code
    reads it: a release without it fails every run, so the deploy rolls back."""

    def has_its_key() -> None:
        # As the profile's user, with its worker's environment (the key file's keys), passed
        # beside the command rather than on it, where any user could read them.
        result = subprocess.run(
            [
                "runuser",
                "-u",
                profile.user,
                "--",
                "/opt/atlas/current/.venv/bin/atlas",
                "model-ready",
            ],
            env=_environ(profile.worker),
            capture_output=True,
            text=True,
            cwd="/",
            check=False,
        )
        if result.returncode:
            raise Failed((result.stderr or result.stdout).strip())

    return (f"{profile.name}'s model has its key", has_its_key)


def _worker_checks(profile: Profile, *, keys_planted: bool) -> list[Check]:
    name, user, unit = profile.name, profile.user, profile.worker

    def stays_up() -> None:
        # A new profile's worker may still be starting; one that crashed was restarted and counted.
        deadline = time.monotonic() + 30
        while (state := _unit_property(unit, "ActiveState")) != "active":
            if time.monotonic() > deadline:
                raise Failed(f"the worker is {state}")
            time.sleep(0.5)
        _expect(_unit_property(unit, "NRestarts"), "0")

    def sees_only_its_home() -> None:
        _expect(_sandboxed(unit, user, "list", PROFILE_HOMES), [name])

    def sees_no_sockets() -> None:
        _expect(_sandboxed(unit, user, "list", PROFILE_SOCKETS), [])

    def config_hidden() -> None:
        _expect(_sandboxed(unit, user, "list", ETC), "denied")

    def no_metadata_or_tailnet() -> None:
        _expect_denied_networks(unit)

    return [
        (f"{name}'s worker is up and hasn't crashed", stays_up),
        *_unit_checks(profile, unit, "worker", keys_planted=keys_planted),
        (f"inside {name}'s worker's sandbox the only home is {name}'s", sees_only_its_home),
        (f"inside {name}'s worker's sandbox no profile's socket is there", sees_no_sockets),
        (f"inside {name}'s worker's sandbox the server's config is hidden", config_hidden),
        (
            f"{name}'s worker can't reach the instance metadata service or the tailnet",
            no_metadata_or_tailnet,
        ),
    ]


def _sandbox_checks(profile: Profile) -> list[Check]:
    name, user = profile.name, profile.user

    def sees_only_itself(directory: Path) -> Callable[[], None]:
        return lambda: _expect(_sandboxed(profile.unit, user, "list", directory), [name])

    def config_hidden() -> None:
        _expect(_sandboxed(profile.unit, user, "list", ETC), "denied")

    def gateway_process_hidden() -> None:
        visible = _sandboxed(profile.unit, user, "pids", Path("/proc"))
        if int(_main_pid("atlas-gateway.service")) in visible:
            raise Failed("the gateway's process is visible")

    def no_metadata_or_tailnet() -> None:
        _expect_denied_networks(profile.unit)

    return [
        (f"{name} can't list the profiles", _bare(user, "list", PROFILE_HOMES, "denied")),
        (f"{name} can't read the key file", _bare(user, "read", ETC / "keys.env", "denied")),
        (
            f"{name} can't open the gateway's socket",
            _bare(user, "connect", GATEWAY_SOCKET, "denied"),
        ),
        (
            f"the gateway can open {name}'s socket",
            _bare("atlas-gateway", "connect", profile.socket, "allowed"),
        ),
        (
            f"the gateway can't enter {name}'s home",
            _bare("atlas-gateway", "list", profile.home, "denied"),
        ),
        (f"inside {name}'s sandbox the only home is {name}'s", sees_only_itself(PROFILE_HOMES)),
        (f"inside {name}'s sandbox the only socket is {name}'s", sees_only_itself(PROFILE_SOCKETS)),
        (f"inside {name}'s sandbox the server's config is hidden", config_hidden),
        (f"inside {name}'s sandbox the gateway's process is invisible", gateway_process_hidden),
        (
            f"{name} can't reach the instance metadata service or the tailnet",
            no_metadata_or_tailnet,
        ),
    ]


def _cross_profile_checks(a: Profile, b: Profile) -> list[Check]:
    def other_process_hidden() -> None:
        for inside in a.units:
            visible = _sandboxed(inside, a.user, "pids", Path("/proc"))
            for other in b.units:
                if int(_main_pid(other)) in visible:
                    raise Failed(f"{other}'s process is visible inside {inside}")

    return [
        (f"{a.name} can't enter {b.name}'s home", _bare(a.user, "list", b.home, "denied")),
        (
            f"{a.name} can't read {b.name}'s token hash",
            _bare(a.user, "read", b.home / ".atlas" / "token.sha256", "denied"),
        ),
        (f"{a.name} can't open {b.name}'s socket", _bare(a.user, "connect", b.socket, "denied")),
        (f"inside {a.name}'s sandboxes {b.name}'s processes are invisible", other_process_hidden),
    ]


def _broker_checks(profiles: list[Profile]) -> list[Check]:
    def refused(user: str, request: dict[str, str], error: str) -> Callable[[], None]:
        def check() -> None:
            asked = json.dumps(request)
            answer = _probe(["runuser", "-u", user, "--"], "broker", BROKER_SOCKET, asked)
            _expect(answer.get("error", answer), error)

        return check

    stranger = "Only root and Atlas's profiles may use the machine broker."
    own_only = "A profile may only wake its own cloud computer."
    checks: list[Check] = [
        (
            "the machine broker turns away anyone but root and the profiles",
            refused("atlas-gateway", {"op": "wake"}, stranger),
        ),
    ]
    for profile, other in zip(profiles, profiles[1:] + profiles[:1], strict=True):
        checks.append(
            (
                f"{profile.name} can't list or make cloud computers",
                refused(profile.user, {"op": "list"}, own_only),
            )
        )
        if other != profile:
            checks.append(
                (
                    f"{profile.name} can't wake {other.name}'s cloud computer",
                    refused(profile.user, {"op": "wake", "profile": other.name}, own_only),
                )
            )
    return checks


def _machine_checks(profile: Profile, machines: dict[str, dict[str, Any]]) -> list[Check]:
    name = profile.name
    machine = machines.get(name)

    def reaches_only_its_own() -> None:
        allowed = _unit_property(profile.unit, "IPAddressAllow").split()
        _expect(allowed, [f"{machine['address']}/32"] if machine else [])
        denied = _unit_property(profile.unit, "IPAddressDeny").split()
        for prefix in PRIVATE_NETWORKS:
            if prefix not in denied:
                raise Failed(f"{prefix} isn't denied (IPAddressDeny={' '.join(denied)})")

    def holds_nothing_of_aws() -> None:
        _expect(
            _ask_broker({"op": "inspect", "profile": name}),
            {"instance_role": None, "metadata": "disabled"},
        )

    checks: list[Check] = [(f"{name} reaches no cloud computer but its own", reaches_only_its_own)]
    if machine:
        checks.append(
            (f"{name}'s cloud computer has no instance role and no metadata", holds_nothing_of_aws)
        )
    return checks


def _machines() -> dict[str, dict[str, Any]]:
    listed = _ask_broker({"op": "list"}).get("machines", [])
    return {machine["profile"]: machine for machine in listed}


def _ask_broker(request: dict[str, Any]) -> dict[str, Any]:
    deadline = time.monotonic() + 30
    while True:
        with socket.socket(socket.AF_UNIX) as broker:
            broker.settimeout(30)
            try:
                broker.connect(str(BROKER_SOCKET))
            except (ConnectionRefusedError, FileNotFoundError):
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.1)
                continue
            broker.sendall(json.dumps(request).encode() + b"\n")
            return json.loads(broker.makefile().readline())


def _plan_rows() -> list[list[str]]:
    return [line.split("\t") for line in _run("profilectl", "plans").stdout.splitlines()]


def _plan_row(email: str) -> list[str]:
    return next((row for row in _plan_rows() if row[0] == email), [email, "", ""])


def _until(done: Callable[[], bool], what: str, seconds: float = 180) -> None:
    """Until the builder (atlas-builder.service) has done `what`."""
    deadline = time.monotonic() + seconds
    while not done():
        if time.monotonic() > deadline:
            raise Failed(f"the builder never {what} it")
        time.sleep(2)


def _signed_in(email: str) -> None:
    """An Account for `email` with no Plan, as its first sign-in at the website makes one."""
    previous = os.umask(0o007)
    try:
        with sqlite3.connect(ACCOUNTS_DB) as store:
            store.execute(
                "INSERT INTO accounts (id, email, created_at) VALUES (?, ?, ?)",
                (f"acc_{secrets.token_hex(8)}", email, time.time()),
            )
    finally:
        os.umask(previous)


def _profilectl_checks(caddy: Caddy) -> list[Check]:
    def lists_running() -> None:
        listed = {
            row[0]: row[1:3]
            for row in (line.split("\t") for line in _run("profilectl", "list").stdout.splitlines())
        }
        _expect(
            {name: listed.get(name) for name in ("alice", "bob")},
            {"alice": ["active", "active"], "bob": ["active", "active"]},
        )

    def accounts_stay_the_gateways() -> None:
        made = [path for path in Path("/var/lib/atlas-gateway").iterdir()]
        _expect(
            all(path.stat().st_gid == grp.getgrnam("atlas-gateway").gr_gid for path in made), True
        )
        _expect(all(path.stat().st_mode & 0o007 == 0 for path in made), True)
        # The gateway writes every sign-in there, so its group must too.
        _expect(all(path.stat().st_mode & 0o060 == 0o060 for path in made), True)

    def mac_one_liner_connects() -> None:
        lines = _run("profilectl", "create", "carol").stdout.splitlines()
        mac = lines[lines.index("On the user's Mac (Terminal):") + 2].strip()
        with tempfile.TemporaryDirectory() as home:
            subprocess.run(
                ["bash", "-c", mac], env={"HOME": home, "PATH": "/usr/bin:/bin"}, check=True
            )
            client_file = Path(home) / ".atlas" / "client.json"
            client = json.loads(client_file.read_text())
            _expect(client_file.stat().st_mode & 0o777, 0o600)
        _expect(client["server_url"], f"https://{caddy.domain}")
        _expect(caddy.get("/health", client["token"])[0], 200)

    def free_plans_are_built_by_the_builder_and_lock_when_they_end() -> None:
        _run("profilectl", "free-plan", "Gina@example.com")
        _expect(["gina@example.com", "free", "not signed in yet"] in _plan_rows(), True)
        _signed_in("frank.lee@example.com")  # as the website's first sign-in leaves an Account
        given = _run("profilectl", "free-plan", "frank.lee@EXAMPLE.com").stdout
        _expect("frank.lee@example.com: a Free plan, now." in given, True)
        _until(lambda: _plan_row("frank.lee@example.com")[2] == "franklee", "built")
        _expect(_run("systemctl", "is-active", "atlas-serve@franklee").stdout.strip(), "active")
        _run("profilectl", "end-plan", "frank.lee@example.com")
        _until(lambda: "locked" in _plan_row("frank.lee@example.com")[2], "locked")
        stopped = _run("systemctl", "is-active", "atlas-serve@franklee", check=False).stdout
        _expect(stopped.strip(), "inactive")
        _run("profilectl", "delete", "franklee", "--purge")

    return [
        (
            "a Free plan is built by the builder, and locks when it ends",
            free_plans_are_built_by_the_builder_and_lock_when_they_end,
        ),
        ("profilectl lists each profile's service and worker as running", lists_running),
        (
            "the Mac one-liner writes a client.json whose token reaches the profile",
            mac_one_liner_connects,
        ),
        (
            "the Accounts store's files stay the gateway's group and nobody else's",
            accounts_stay_the_gateways,
        ),
    ]


def _caddy_logs_no_token(caddy: Caddy) -> None:
    marker = "atlas-bearer.conformance-log-marker"
    # A sign-in's one-time code, and an admin link, which is itself the path.
    code, link = "conformance-code-marker", "c0ffee" * 10 + "c0ff"
    _run("systemctl", "stop", "atlas-gateway")
    try:  # the failed dial to the gateway is what Caddy logs, with the request's headers
        status, _ = caddy.get("/voice/dictate", marker, **{"Sec-WebSocket-Protocol": marker})
        _expect(status, 502)
        _expect(caddy.get(f"/oauth/callback?code={code}&state=x")[0], 502)
        _expect(caddy.get(f"/connect/nobody.{link}")[0], 502)
    finally:
        _run("systemctl", "start", "atlas-gateway")
    time.sleep(1)
    log = _run("journalctl", "-u", "caddy", "--no-pager", "--since", "-5min").stdout
    _expect(
        (marker in log, code in log, link in log, "dial unix" in log, "/connect/-" in log),
        (False, False, False, True, True),
    )


def _set_key_refuses_bad_input() -> None:
    before = (ETC / "keys.env").read_bytes()
    refused = [
        ("lower_case", "abc\n"),
        ("GOOD_NAME", "has space\n"),
        ("GOOD_NAME", "\n"),
        ("GOOD_NAME", "two\nlines\n"),
    ]
    for name, piped in refused:
        if _run("set-key", name, check=False, stdin=piped).returncode == 0:
            raise Failed(f"set-key accepted {name}={piped!r}")
    _expect((ETC / "keys.env").read_bytes() == before, True)


def _set_key_reaches_the_profiles() -> None:
    set_key = _run(
        "set-key", "ATLAS_CONFORMANCE_SET_KEY", check=False, stdin="sk-set.by_conformance\n"
    )
    if set_key.returncode:
        said = (set_key.stdout + set_key.stderr).strip().splitlines()[-15:]
        raise Failed("set-key failed:\n" + "\n".join(said))
    _expect(
        [_environ(unit).get("ATLAS_CONFORMANCE_SET_KEY") for unit in Profile("alice").units],
        ["sk-set.by_conformance", "sk-set.by_conformance"],
    )
    info = (ETC / "keys.env").stat()
    _expect((info.st_uid, info.st_mode & 0o777), (0, 0o600))


def _lifecycle_checks(caddy: Caddy, tokens: dict[str, str]) -> list[Check]:
    def retiring_needs_a_computer_of_its_own() -> None:
        _expect(_run("profilectl", "retire-shared-key", "bob", check=False).returncode != 0, True)

    def rotation_cuts_off_the_old_token() -> None:
        new = json.loads(_run("profilectl", "rotate-token", "bob", "--json").stdout)["token"]
        _expect((caddy.get("/health", tokens["bob"])[0], caddy.get("/health", new)[0]), (401, 200))
        tokens["bob"] = new

    def deleting_cuts_off_and_keeps_data() -> None:
        dave = Profile("dave")
        token = json.loads(_run("profilectl", "create", dave.name, "--json").stdout)["token"]
        _run("profilectl", "delete", dave.name)
        _expect(caddy.get("/health", token)[0], 401)
        _expect(_user_exists(dave.user), False)
        for unit in dave.units:
            _expect(
                [_unit_property(unit, p) for p in ("UnitFileState", "ActiveState")],
                ["disabled", "inactive"],
            )
        _expect(dave.home.exists(), False)
        kept = list(DELETED_HOMES.glob(f"{dave.name}-*"))
        _expect([(path / ".atlas" / "atlas.db").exists() for path in kept], [True])
        _expect({path.stat().st_uid for path in kept[0].rglob("*")}, {0})

    def purging_deletes_the_data() -> None:
        erin = Profile("erin")
        _run("profilectl", "create", erin.name, "--json")
        _run("profilectl", "delete", erin.name, "--purge")
        _expect(erin.home.exists(), False)
        _expect([path.name for path in DELETED_HOMES.glob(f"{erin.name}-*")], [])

    return [
        (
            "profilectl refuses to retire a shared key a profile made with Devices never had",
            retiring_needs_a_computer_of_its_own,
        ),
        (
            "Caddy's error log keeps no token, sign-in code or admin link when the gateway is down",
            lambda: _caddy_logs_no_token(caddy),
        ),
        (
            "rotating a token cuts off the old one and the new one works",
            rotation_cuts_off_the_old_token,
        ),
        (
            "deleting a profile cuts it off, removes its user and keeps its data root-only",
            deleting_cuts_off_and_keeps_data,
        ),
        ("purging a profile deletes its data", purging_deletes_the_data),
        (
            "set-key refuses a bad name or value and leaves the file alone",
            _set_key_refuses_bad_input,
        ),
        (
            "a key set with set-key reaches every profile unit and the file stays root's",
            _set_key_reaches_the_profiles,
        ),
    ]


def _bare(user: str, kind: str, target: Path, expected: object) -> Callable[[], None]:
    # As the bare Linux user: only file permissions stand in the way.
    return lambda: _expect(_probe(["runuser", "-u", user, "--"], kind, target), expected)


def _sandboxed(unit: str, user: str, kind: str, target: Path) -> Any:
    # As `user` inside `unit`'s own mount namespace: what the service's code sees.
    account = pwd.getpwnam(user)
    prefix = [
        "nsenter", f"--target={_main_pid(unit)}", "--mount", "--wd=/",
        f"--setuid={account.pw_uid}", f"--setgid={account.pw_gid}", "--",
    ]  # fmt: skip
    return _probe(prefix, kind, target)


def _expect_denied_networks(unit: str) -> None:
    denied = _unit_property(unit, "IPAddressDeny").split()
    for prefix in DENIED_NETWORKS:
        if prefix not in denied:
            raise Failed(f"{prefix} isn't denied (IPAddressDeny={' '.join(denied)})")


def _add_conformance_key() -> None:
    keys = ETC / "keys.env"
    if CONFORMANCE_KEY not in keys.read_text():
        with keys.open("a") as file:
            file.write(f"{CONFORMANCE_KEY}=planted-by-conformance\n")


def _running_release(unit: str, release: Path) -> None:
    command = Path(f"/proc/{_main_pid(unit)}/cmdline").read_bytes().split(b"\0")
    # The builder is profilectl's `work`, run by the release's Python.
    ours = {str(release / ".venv/bin/atlas").encode(), str(release / PROFILECTL).encode()}
    if not ours & set(command[:2]):
        raise Failed(f"{unit} is still running another release")


if __name__ == "__main__":
    main()
