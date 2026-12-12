"""Users' Accounts, Plans and profiles on the server: `profilectl free-plan | plans | end-plan |
invite | guests |
set-email | create | list | rotate-token | retire-shared-key | delete | give-cloud-computer |
langfuse-address |
challenges | migrate | compact | reset | restore-databases | restart | work |
instantly-workspace | …`.

A paid Plan, or a Free plan's first sign-in, has the builder (`profilectl work`, run by
atlas-builder.service) make the Account's profile; `free-plan` puts emails on the Free plan guest
list (docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md); `invite`
prints an Account's invite link, whose guests get a free week
(docs/adr/2026-11-25-an-invite-link-gives-a-free-week-that-starts-in-the-app.md), and `guests`
each guest's report and what they told Esoteria
(docs/adr/2026-11-25-a-guests-feedback-reaches-the-developer-through-the-builder.md). Each
profile's token is held by the gateway alone (`atlas.gateway.accounts`); a computer reaches the
profile with its own Device key. `migrate` gives a profile made before Devices its token and an
Account with a Free plan. What's done to a profile is `profiles.py`'s.

Runs as root through /usr/local/sbin/profilectl with the live release's Python.
"""

import argparse
import fcntl
import json
import logging
import os
import secrets
import subprocess
import sys
import time
from datetime import UTC, datetime
from getpass import getpass
from pathlib import Path
from typing import Any, cast

from profile_reset import reset
from profiles import (
    Profile,
    ProfileError,
    ServerHands,
    as_profile,
    ask_broker,
    compact,
    delete,
    die,
    exists,
    give_cloud_computer,
    make,
    migrate,
    open_accounts,
    read_challenges,
    read_registry,
    register,
    registered_profiles,
    restart,
    restore_databases,
    rotate_token,
    running_units,
    set_langfuse_address,
    write_registry,
)

from atlas import paths
from atlas.builder import guest_report, letters
from atlas.builder.builder import Builder
from atlas.builder.telling import SLACK_WEBHOOK, ServerTell
from atlas.gateway import invite_pages, settings, stripe
from atlas.gateway.accounts import Account, Accounts, EmailTaken, normal_email
from atlas.gateway.invites import Guest
from atlas.gateway.plans import good

LOCK = Path("/etc/atlas/profilectl.lock")
# How often the builder looks for jobs, and sweeps every Account.
LOOK_EVERY = 5.0
SWEEP_EVERY = 60.0


def main(argv: list[str] | None = None) -> None:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "reset" and args.json and not args.next_tester:
        parser.error("reset --json prints the next tester's key: give --next-tester too")
    try:
        if args.command == "work":
            _work()
            return
        # One command at a time, the builder's jobs too: registry edits are read-modify-write.
        with _locked():
            _command(args)
    except ProfileError as failed:
        sys.exit(f"profilectl: {failed}")


def _command(args: argparse.Namespace) -> None:
    if args.command == "free-plan":
        _free_plan(_emails(args.emails, args.source), _until(args.until))
    elif args.command == "plans":
        _plans()
    elif args.command == "end-plan":
        _end_plan(args.email)
    elif args.command == "invite":
        _invite(normal_email(args.email), args.places)
    elif args.command == "guests":
        with open_accounts() as accounts:
            print(guest_report.said(guest_report.rows(accounts, ServerHands(), time.time())))
    elif args.command == "set-email":
        _set_email(Profile.named(args.name), args.email)
    elif args.command == "create":
        _create(Profile.named(args.name), as_json=args.json)
    elif args.command == "rotate-token":
        _rotate_token(Profile.named(args.name), as_json=args.json)
    elif args.command == "retire-shared-key":
        _retire_shared_key(Profile.named(args.name), force=args.force)
    elif args.command == "delete":
        delete(Profile.named(args.name), purge=args.purge)
    elif args.command == "give-cloud-computer":
        give_cloud_computer(Profile.named(args.name))
        print(f"{args.name} has its cloud computer.")
    elif args.command == "challenges":
        read_challenges(Profile.named(args.name))
    elif args.command == "langfuse-address":
        set_langfuse_address(args.address)
        print("Every profile copies its Traces to that Langfuse, and each one made from now on.")
    elif args.command == "source-event":
        _source_event(args)
    elif args.command == "instantly-workspace":
        _instantly_workspace(Profile.named(args.name))
    elif args.command == "linear-event":
        _linear_event(args)
    elif args.command == "migrate":
        for profile in registered_profiles():
            migrate(profile, copy_for=args.copy_for)
            _adopt(profile)
    elif args.command == "compact":
        compact(Profile.named(args.name))
    elif args.command == "reset":
        _reset(
            Profile.named(args.name),
            email=args.email,
            next_tester=args.next_tester,
            as_json=args.json,
        )
    elif args.command == "restore-databases":
        restored = restore_databases(args.release, taken_since=args.taken_since)
        names = ", ".join(profile.name for profile in restored) or "none"
        print(f"Databases put back as they were before release {args.release}: {names}")
    elif args.command == "restart":
        # A Locked profile stays stopped.
        with open_accounts() as accounts:
            locked = {a.profile for a in accounts.every_account() if a.locked_at is not None}
        restart([profile for profile in registered_profiles() if profile.name not in locked])
    else:
        _list()


def _parser() -> argparse.ArgumentParser:
    """profilectl's command line: each command and what it takes."""
    parser = argparse.ArgumentParser(prog="profilectl")
    commands = parser.add_subparsers(dest="command", required=True)
    _add_plan_commands(commands)
    create = commands.add_parser(
        "create", help="add a profile with a Free plan and print how to connect one computer"
    )
    create.add_argument("name")
    create.add_argument("--json", action="store_true", help="print the computer's key as JSON")
    set_email = commands.add_parser(
        "set-email", help="the work email a profile's user signs in with; a Free plan with no end"
    )
    set_email.add_argument("name")
    set_email.add_argument("email")
    commands.add_parser("list", help="every profile, its Account, Devices and whether it runs")
    rotate = commands.add_parser(
        "rotate-token",
        help="a new token; every Device and the shared key are signed out, one new key printed",
    )
    rotate.add_argument("name")
    rotate.add_argument("--json", action="store_true", help="print the computer's key as JSON")
    retire = commands.add_parser(
        "retire-shared-key",
        help="stop the key a profile was set up with before Devices, once its computer has its own",
    )
    retire.add_argument("name")
    retire.add_argument(
        "--force", action="store_true", help="even with no computer signed in with its own key"
    )
    delete_command = commands.add_parser(
        "delete", help="remove a profile; its home is kept unless --purge"
    )
    delete_command.add_argument("name")
    delete_command.add_argument("--purge", action="store_true", help="also delete the user's data")
    give = commands.add_parser(
        "give-cloud-computer",
        help="a cloud computer for a profile made before this server had them; restarts it",
    )
    give.add_argument("name")
    challenges = commands.add_parser(
        "challenges",
        help="a profile's cloud computer's challenge counts by day, site, kind and route; "
        "never wakes it",
    )
    challenges.add_argument("name")
    migrate_command = commands.add_parser(
        "migrate", help="bring every profile's database up to date (deploys)"
    )
    migrate_command.add_argument(
        "--copy-for",
        metavar="RELEASE",
        help="copy each database beside itself for this release first; put it back if migrating "
        "fails, and stop",
    )
    shrink = commands.add_parser("compact", help="free a database's space; the profile stops then")
    shrink.add_argument("name")
    _add_reset(commands)
    put_back = commands.add_parser(
        "restore-databases",
        help="put back the copies a release's deploy took before migrating; stops those profiles",
    )
    put_back.add_argument("release", help="the release's 12-character commit")
    put_back.add_argument(
        "--taken-since", type=float, metavar="EPOCH", help="only copies taken since then"
    )
    commands.add_parser(
        "langfuse-address", help="where every profile copies its Traces: Esoteria's Langfuse"
    ).add_argument("address", help="such as http://10.0.1.23:3000")
    commands.add_parser(
        "restart", help="enable and restart every profile's API and worker (deploys, set-key)"
    )
    commands.add_parser("work", help="the builder: run jobs and sweeps until stopped (its unit)")
    events = commands.add_parser(
        "linear-event", help="register or remove a profile's opaque event route"
    )
    events.add_argument("name")
    events.add_argument("route")
    events.add_argument("connection_id")
    events.add_argument("--remove", action="store_true")
    workspace = commands.add_parser(
        "instantly-workspace",
        help="store a profile's Atlas-supplied Instantly workspace key (hidden, or piped)",
    )
    workspace.add_argument("name")
    source = commands.add_parser("source-event", help="register a verified provider callback route")
    source.add_argument("name")
    source.add_argument("provider", choices=("google", "graph", "custom"))
    source.add_argument("route")
    source.add_argument("--remove", action="store_true")
    return parser


def _add_plan_commands(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:  # pyright: ignore[reportPrivateUsage] - argparse names no public type for its subcommands
    """Free plans, the guest list and invite links."""
    free = commands.add_parser(
        "free-plan",
        help="give emails a Free plan: their Atlas is built the first time each signs in",
    )
    free.add_argument("emails", nargs="*")
    free.add_argument("--from", dest="source", type=Path, help="a file of emails, one a line")
    free.add_argument("--until", help="the last day it's free, YYYY-MM-DD (default: no end)")
    commands.add_parser("plans", help="every Account: its Plan, its Atlas, and the guest list")
    end = commands.add_parser("end-plan", help="end an email's Free plan now; its Atlas locks")
    end.add_argument("email")
    invite = commands.add_parser(
        "invite", help="print an Account's invite link, its places left and its guests"
    )
    invite.add_argument("email")
    invite.add_argument("--places", type=int, help="how many guests the link takes from now on")
    commands.add_parser(
        "guests",
        help="every invited guest: installed, Gmail, back on day 3, invited anyone, feedback",
    )


def _add_reset(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:  # pyright: ignore[reportPrivateUsage] - argparse names no public type for its subcommands
    wipe = commands.add_parser(
        "reset",
        help="a test profile handed out again: backed up, then Forget everything and compacted",
    )
    wipe.add_argument("name")
    wipe.add_argument("--email", required=True, help="its Account's email, as `list` shows it")
    wipe.add_argument(
        "--next-tester",
        action="store_true",
        help="for its next tester: Atlas's own past work and every brief and file it made too, "
        "then every computer signed out and one new key printed, as rotate-token does",
    )
    wipe.add_argument(
        "--json", action="store_true", help="print the next tester's key and the backup as JSON"
    )


class _locked:
    """profilectl's one lock, held while a command or one round of the builder's runs."""

    def __enter__(self) -> None:
        self._fd = os.open(LOCK, os.O_WRONLY | os.O_CREAT, 0o600)
        fcntl.flock(self._fd, fcntl.LOCK_EX)

    def __exit__(self, *_: object) -> None:
        os.close(self._fd)


def _emails(given: list[str], source: Path | None) -> list[str]:
    emails = [*given, *(source.read_text().split() if source else [])]
    wrong = [email for email in emails if "@" not in email]
    if wrong or not emails:
        die(f"{', '.join(wrong) or 'no emails'}: give work emails, or --from a file of them")
    return list(dict.fromkeys(normal_email(email) for email in emails))


def _until(day: str | None) -> float | None:
    """The end of `day` (UTC), when a Free plan stops being free."""
    if day is None:
        return None
    try:
        start = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError:
        die(f"{day!r}: give the date as YYYY-MM-DD")
    return start.timestamp() + 86_400


def _free_plan(emails: list[str], until: float | None) -> None:
    """Each email on the guest list; an Account that already signed in gets its Free plan now,
    and its Atlas built (or kept, if it has one)."""
    server_url = paths.SERVER_URL.read_text().strip()
    most = settings.read().most_reps
    tell = _tell()
    with open_accounts() as accounts:
        for email in emails:
            account = accounts.account_for_email(email)
            if account is None:
                accounts.plans.add_to_guest_list(email, until)
                _send(tell, email, letters.given(email, server_url, until))
                print(f"{email}: a Free plan when they first sign in at {server_url}.")
                continue
            accounts.plans.give_free(account.id, until)
            if account.profile is None and not accounts.jobs.build_or_wait(account.id, most):
                print(f"{email}: a Free plan; the server is full, so they're on the waiting list.")
            else:
                print(f"{email}: a Free plan, now.")


def _end_plan(email: str) -> None:
    with open_accounts() as accounts:
        account = accounts.account_for_email(email)
        if account is None or not accounts.plans.end_free(account.id):
            die(f"{email} has no Free plan going")
    print(f"{email}'s Free plan has ended; the builder locks their Atlas.")


def _invite(email: str, places: int | None) -> None:
    """The Account's invite link, made if it has none, with `places` set when given."""
    if places is not None and places < 0:
        die("--places: give 0 or more")
    server_url = paths.SERVER_URL.read_text().strip()
    with open_accounts() as accounts:
        account = accounts.account_for_email(email)
        if account is None:
            die(f"{email} has no Account: they sign in at {server_url} first")
        invite = accounts.invites.of(account.id, places=places)
        guests = accounts.invites.guests_of(account.id)
        print(invite_pages.link(server_url, invite.code))
        print(f"{accounts.invites.places_left(invite)} of {invite.places} places left.")
        for guest in guests:
            held = accounts.account(guest.account)
            week = f"started {_day(guest.started_at)}" if guest.started_at else "not started"
            who = held.email if held else guest.account
            print(f"  {who}: joined, free week {week}{_earned(guest)}")


def _earned(guest: Guest) -> str:
    """What the guest earned their inviter, as `invite` lists it."""
    if guest.reward == "free-days":
        return f", 3 days given (until {_day(guest.reward_until)})"
    if guest.reward == "paid-days":
        return f", 3 days given (next charge {_day(guest.reward_until)})"
    if guest.reward == "nothing":
        return ", no days"
    return ", 3 days owed" if guest.started_at else ""


def _plans() -> None:
    """Every Account, and every guest-list email not yet signed in."""
    with open_accounts() as accounts:
        now = time.time()
        rows = [_plan_row(accounts, account, now) for account in accounts.every_account()]
        guests = [
            [email, "free" + _ends(until), "not signed in yet"]
            for email, until, given in accounts.plans.guest_list()
            if given is None
        ]
    if not rows and not guests:
        print("no Accounts")
    for row in [*rows, *guests]:
        print("\t".join(row))


def _plan_row(accounts: Accounts, account: Account, now: float) -> list[str]:
    plan = accounts.plans.of(account.id)
    if plan is None:
        held = "no plan"
    else:
        held = f"{plan.kind}{_ends(plan.until)} ({plan.status})" + (
            "" if good(plan, now) else ", ended"
        )
    if account.id in accounts.jobs.waiting():
        atlas = "waiting: the server is full"
    elif account.profile is None:
        atlas = "building" if accounts.jobs.pending(account.id, "build") else "no Atlas"
    elif account.locked_at is not None:
        atlas = f"{account.profile}, locked, deleted {_day(account.keep_until)}"
    else:
        atlas = account.profile
    return [account.email or "(no email)", held, atlas]


def _ends(until: float | None) -> str:
    return f" until {_day(until)}" if until is not None else ""


def _day(at: float | None) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(at)) if at is not None else "-"


def _set_email(profile: Profile, email: str) -> None:
    """An existing user's Account takes their email and a Free plan with no end."""
    if not profile.registered():
        die(f"no profile named {profile.name!r}")
    with open_accounts() as accounts:
        account = accounts.account_of_profile(profile.name) or accounts.make_account(
            None, profile=profile.name
        )
        try:
            accounts.set_email(account.id, email)
        except EmailTaken:
            die(f"{email} is another Account's")
        accounts.plans.give_free(account.id, None)
    server_url = paths.SERVER_URL.read_text().strip()
    print(f"{profile.name}'s user signs in with {email} at {server_url}/sign-in.")


def _create(profile: Profile, *, as_json: bool) -> None:
    """A profile made by hand, with an Account (no email yet) on a Free plan with no end."""
    if exists(profile):
        die(f"profile {profile.name} already exists")
    make(profile)
    with open_accounts() as accounts:
        account = accounts.make_account(None, profile=profile.name)
        accounts.plans.give_free(account.id, None)
    _hand_over(profile, as_json=as_json, done=f"Profile {profile.name} is running.")


def _work() -> None:
    """The builder, until its unit stops it: due jobs every few seconds, every Account swept every
    minute, each round under profilectl's lock."""
    logging.basicConfig(level=logging.INFO, format="%(name)s %(levelname)s %(message)s")
    with open_accounts() as accounts:
        builder = Builder(
            accounts,
            ServerHands(),
            _tell(),
            stripe.Payments(os.environ.get(stripe.SECRET_KEY, "")),
            lambda: settings.read().most_reps,
            paths.SERVER_URL.read_text().strip(),
            time.time,
            lambda: settings.read().free_week_model_usd,
        )
        swept = 0.0
        while True:
            with _locked():
                if time.monotonic() - swept >= SWEEP_EVERY:
                    builder.sweep()
                    swept = time.monotonic()
                while builder.run_due():
                    pass
            time.sleep(LOOK_EVERY)


def _tell() -> ServerTell:
    try:
        sender = letters.sender_from(paths.SERVER_EMAIL)
    except ValueError as wrong:
        print(f"profilectl: {wrong}", file=sys.stderr)
        sender = None
    return ServerTell(sender, os.environ.get(SLACK_WEBHOOK) or _gateway_secret(SLACK_WEBHOOK))


def _gateway_secret(name: str) -> str | None:
    """A secret in the gateway's own file, for a command run by hand (the builder's unit loads
    the file itself)."""
    try:
        lines = Path("/etc/atlas/gateway-secrets.env").read_text().splitlines()
    except OSError:
        return None
    found = [line.partition("=")[2] for line in lines if line.startswith(f"{name}=")]
    return found[-1].strip() if found else None


def _send(tell: ServerTell, to: str, letter: letters.Letter) -> None:
    try:
        tell.email(to, letter)
    except Exception as failed:  # noqa: BLE001 - the Plan stands; they can be told by hand
        print(f"The email to {to} wasn't sent ({failed}).", file=sys.stderr)


def _linear_event(args: argparse.Namespace) -> None:
    from atlas.linear_event_route import ROUTE

    profile = Profile.named(args.name)
    if not profile.registered() or not ROUTE.fullmatch(args.route):
        die("select a registered profile and a 32-character random hexadecimal route")
    registry = read_registry()
    events = registry.setdefault("linear_events", {})
    previous = events.get(args.route)
    binding = {"profile": profile.name, "connection_id": args.connection_id}
    if previous and previous != binding:
        die("that route already belongs to another connection")
    if args.remove:
        events.pop(args.route, None)
    else:
        events[args.route] = binding
    write_registry(registry)


def _rotate_token(profile: Profile, *, as_json: bool) -> None:
    """A lost computer: every Device and the shared key signed out, the profile's token new."""
    if not profile.registered():
        die(f"no profile named {profile.name!r}")
    rotate_token(profile)
    done = f"{profile.name} has a new token; every computer it had is signed out.{_stays(profile)}"
    _hand_over(profile, as_json=as_json, done=done)


def _reset(profile: Profile, *, email: str, next_tester: bool, as_json: bool) -> None:
    """A test profile reset; for its next tester, the line they paste printed after it."""
    backup = reset(profile, email=email, next_tester=next_tester)
    done = f"{profile.name} is reset; its backup from before is {backup}"
    if not next_tester:
        print(done)
        return
    done += f". Every computer it had is signed out.{_stays(profile)}"
    _hand_over(profile, as_json=as_json, done=done, backup=str(backup))


def _stays(profile: Profile) -> str:
    return "" if running_units(profile) else " It is stopped and stays so; start it to use this."


def _retire_shared_key(profile: Profile, *, force: bool) -> None:
    """The shared key stops at the gateway; refused while no computer has signed in with a key of
    its own, which would leave the user's desktop signed out."""
    if not profile.has_shared_key():
        die(f"{profile.name} has no shared key")
    with open_accounts() as accounts:
        account = accounts.account_of_profile(profile.name)
        devices = accounts.devices(account.id) if account else []
        own = [d for d in devices if d.kind == "desktop"]
    if not own and not force:
        die(
            f"no computer of {profile.name}'s has signed in with its own key yet; once its desktop "
            "signs in (Settings, or Signed out's Sign in), run this again, or pass --force"
        )
    register(profile)
    print(f"{profile.name}'s shared key is retired; its {len(own)} computers keep their own keys.")


def _adopt(profile: Profile) -> None:
    """A profile made before Devices gets a token only the gateway holds, its shared key still
    reaching it until retired; and one made before Plans an Account with a Free plan with no
    end."""
    with open_accounts() as accounts:
        if accounts.profile_token(profile.name) is None:
            token = secrets.token_hex(32)
            as_profile(profile, "token", "set", stdin=token)
            accounts.set_profile_token(profile.name, token)
        if accounts.account_of_profile(profile.name) is None:
            account = accounts.make_account(None, profile=profile.name)
            accounts.plans.give_free(account.id, None)


def _hand_over(profile: Profile, *, as_json: bool, done: str, **also: str) -> None:
    """A new desktop Device for one computer, its key printed once in the line that saves it;
    `also` goes in the JSON beside it."""
    with open_accounts() as accounts:
        account = accounts.account_of_profile(profile.name)
        if account is None:
            die(f"{profile.name} has no Account; run profilectl migrate")
        _, key = accounts.add_device(account.id, "desktop", "Set up by an admin")
    server_url = paths.SERVER_URL.read_text().strip()
    if as_json:
        print(json.dumps({"name": profile.name, "token": key, "server_url": server_url, **also}))
        return
    mac, windows = one_liners(server_url, key)
    print(f"{done} This computer's key is shown once; sign it out in Settings if it leaks.\n")
    print(f"On the user's Mac (Terminal):\n\n  {mac}\n")
    print(f"On the user's Windows PC (PowerShell):\n\n  {windows}")


def one_liners(server_url: str, token: str) -> tuple[str, str]:
    """The line a user pastes to write ~/.atlas/client.json, the file the desktop reads."""
    client = json.dumps({"server_url": server_url, "token": token})
    mac = f"mkdir -p ~/.atlas && (umask 077 && printf '%s\\n' '{client}' > ~/.atlas/client.json)"
    windows = (
        'New-Item -ItemType Directory -Force "$HOME\\.atlas" | Out-Null; '
        f"Set-Content -Encoding ascii \"$HOME\\.atlas\\client.json\" '{client}'"
    )
    return mac, windows


def _list() -> None:
    profiles = registered_profiles()
    if not profiles:
        print("no profiles")
    listed = ask_broker({"op": "list"}) or {}
    machines = {m["profile"]: m for m in cast(list[dict[str, Any]], listed.get("machines", []))}
    with open_accounts() as accounts:
        held = {profile.name: accounts.account_of_profile(profile.name) for profile in profiles}
        signed_in = {
            name: accounts.devices(account.id) if account else [] for name, account in held.items()
        }
    for profile in profiles:
        states = subprocess.run(
            ["systemctl", "is-active", *profile.units], capture_output=True, text=True, check=False
        ).stdout.split()
        machine = machines.get(profile.name)
        computer = (
            f"cloud computer {machine['state']}, {machine['awake_hours']} h awake this month"
            if machine
            else "no cloud computer"
        )
        account = held[profile.name]
        email = account.email if account and account.email else "no email"
        shared = " and the shared key" if profile.has_shared_key() else ""
        devices = signed_in[profile.name]
        print(
            "\t".join([profile.name, *states, computer, email, f"{len(devices)} Devices{shared}"])
        )


def _instantly_workspace(profile: Profile) -> None:
    """The key of the user's workspace in Esoteria's Instantly account, given to the profile as its
    Atlas-supplied Instantly connection (`atlas instantly-workspace set`, as the profile's user)."""
    if not profile.registered():
        die(f"{profile.name!r} isn't a profile")
    key = (
        getpass("The workspace's Instantly API key: ")
        if sys.stdin.isatty()
        else sys.stdin.readline().strip()
    )
    as_profile(profile, "instantly-workspace", "set", stdin=key)


def _source_event(args: argparse.Namespace) -> None:
    from atlas.source_event_route import ROUTE

    profile = Profile.named(args.name)
    if not profile.registered() or not ROUTE.fullmatch(args.route):
        die("select a registered Profile and a random 32-character hexadecimal route")
    registry = read_registry()
    entries = registry.setdefault("source_events", {}).setdefault(args.provider, {})
    previous = entries.get(args.route)
    binding = {"profile": profile.name}
    if previous and previous != binding:
        die("that callback route belongs to another Profile")
    if args.remove:
        entries.pop(args.route, None)
    else:
        entries[args.route] = binding
    write_registry(registry)


if __name__ == "__main__":
    main()
