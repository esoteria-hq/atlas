"""The atlas CLI: profile API, worker, migration, compaction, Forget everything, retirement, runs'
Traces and Reruns, the cache report, the prompt a kind of run sends, the Rolodex's accuracy, the
cloud computer's setup and challenge counts and the Profile's Atlas-supplied Instantly workspace.

A command loads only what it runs: the modules a command needs are imported where it runs, and
of the modules that add their own commands (`COMMAND_MODULES`) only the one named is loaded, all
of them when none is (`atlas`, `atlas --help`). Loading the whole engine first made every command
wait about two seconds before it began (`atlas trace` among them)."""

import argparse
import faulthandler
import importlib
import sys
from collections.abc import Awaitable, Sequence
from typing import TYPE_CHECKING, Protocol

from atlas import credential_logging, paths

if TYPE_CHECKING:
    from atlas.integrations.providers import Providers
    from atlas.linear_event_setup import CommandParsers
    from atlas.proactive.worker import Clock, Worker

# The modules that add commands of their own, by the command each adds and the function adding it.
COMMAND_MODULES: dict[str, tuple[str, str]] = {
    "linear-event": ("atlas.linear_event_setup", "add_command"),
    "slack-event": ("atlas.slack_event_setup", "add_command"),
    "graph-event": ("atlas.graph_event_setup", "add_command"),
    "instantly-workspace": ("atlas.instantly_workspace", "add_command"),
    "trace": ("atlas.trace_command", "add_command"),
    "rerun": ("atlas.rerun_command", "add_command"),
    "prompt": ("atlas.prompt_command", "add_command"),
    "model-balance": ("atlas.model_balance", "add_command"),
    "model-ready": ("atlas.model_balance", "add_ready_command"),
}


def _langfuse(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    import getpass

    from atlas import langfuse_config
    from atlas.langfuse_check import langfuse_check_command

    if args.action == "check":
        sys.exit(langfuse_check_command())
    if args.action == "off":
        langfuse_config.switch_off()
        print("This profile's Traces are no longer copied to Langfuse.")
        return
    if sys.stdin.isatty():
        public_key = input("Langfuse public key (pk-lf-...): ").strip()
        secret_key = getpass.getpass("Langfuse secret key (sk-lf-...): ").strip()
    else:
        public_key, secret_key = sys.stdin.readline().strip(), sys.stdin.readline().strip()
    try:
        langfuse_config.switch_on(args.address, public_key, secret_key)
    except ValueError as refused:
        parser.exit(2, f"atlas langfuse set: {refused}\n")
    print(f"This profile's Traces are copied to {args.address.rstrip('/')} from now on.")


def main(argv: Sequence[str] | None = None) -> None:
    credential_logging.install()
    given = list(sys.argv[1:] if argv is None else argv)
    parser = _parser(given)
    args = parser.parse_args(given)
    if args.command in COMMAND_MODULES:
        _own_command(args, parser)
    else:
        _builtin(args, parser)


def _own_command(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """A command one of `COMMAND_MODULES` adds, run by its module."""
    if args.command == "slack-event":
        from datetime import UTC, datetime

        from atlas import slack_event_setup

        slack_event_setup.run_command(args, parser, lambda: datetime.now(UTC))  # noqa: TID251 - a developer command, stamped with real time
    elif args.command == "graph-event":
        from datetime import UTC, datetime

        from atlas import graph_event_setup

        graph_event_setup.run_command(args, parser, lambda: datetime.now(UTC))  # noqa: TID251 - a developer command, stamped with real time
    elif args.command == "linear-event":
        from atlas.linear_event_setup import run_command

        run_command(args, parser)
    elif args.command == "instantly-workspace":
        from atlas import instantly_workspace

        instantly_workspace.run_command(parser)
    elif args.command == "trace":
        from atlas import trace_command

        trace_command.run_command(args, parser)
    elif args.command == "rerun":
        from atlas import rerun_command

        rerun_command.run_command(args, parser)
    elif args.command == "prompt":
        from atlas import prompt_command

        prompt_command.run_command(args, parser)
    elif args.command == "model-balance":
        from atlas import model_balance

        model_balance.run_command(args, parser)
    elif args.command == "model-ready":
        from atlas import model_balance

        model_balance.run_ready(parser)


def _builtin(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """A service this module starts itself, or else one of the profile's own commands."""
    if args.command == "serve":
        _serve(args)
    elif args.command == "worker":
        import asyncio

        from atlas import config, log_lines
        from atlas.harness.openai_transport import client_from_config
        from atlas.integrations.providers import providers_from_config
        from atlas.integrations.tokens import prime_credentials
        from atlas.proactive import run_metrics
        from atlas.proactive.worker import SystemClock, Worker
        from atlas.store import db

        prime_credentials()
        log_lines.configure(profile=config.profile_name())
        faulthandler.enable()
        providers, clock = providers_from_config(), SystemClock()
        worker = Worker(
            db.connect(),
            providers,
            clock,
            openai=client_from_config(),
            after_look=(run_metrics.publisher(),),
        )
        asyncio.run(_worker_watched(worker, providers, clock))
    else:
        _profile_command(args, parser)


def _profile_command(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """One of the profile's own commands, run once on its home."""
    from contextlib import closing

    from atlas.store import db

    if args.command == "retire":
        from atlas.store import retirement

        connection = db.connect()
        try:
            retirement.retire(connection)
        finally:
            connection.close()
    elif args.command == "migrate":
        db.connect().close()
    elif args.command == "compact":
        from atlas.store import compaction

        result = compaction.compact()
        print(result.said)
        if not result.compacted:
            raise SystemExit(1)
    elif args.command == "forget-everything":
        from atlas.api import forget_command

        forget_command.run_command(next_tester=args.next_tester)
    elif args.command in {"cache", "cost"}:
        import time

        from atlas.cache_report import print_report
        from atlas.cost_report import print_report as print_cost_report

        report = print_report if args.command == "cache" else print_cost_report
        with closing(db.connect()) as connection:
            report(connection, days=args.days, now=time.time())  # noqa: TID251 - a developer command, stamped with real time
    elif args.command == "lessons":
        import time

        from atlas.store import jobs, lessons_review

        with closing(db.connect()) as connection:
            jobs.set_due_now(connection, lessons_review.JOB, now=time.time())  # noqa: TID251 - a developer command, stamped with real time
        print("The Lessons review is due now: the running engine starts it within a second.")
    elif args.command == "rolodex":
        from atlas.store import rolodex_log

        sys.stdout.write(rolodex_log.accuracy_said(rolodex_log.accuracy()))
    elif args.command == "langfuse":
        _langfuse(args, parser)
    elif args.command == "guest-week":
        from atlas.store import guest_feedback

        with closing(db.connect()) as connection:
            guest_feedback.set_week(connection, started_at=args.started_at, paid_at=args.paid_at)
    elif args.command == "cloud-computer":
        _cloud_computer(args, parser)
    elif args.command == "chrome":
        _atlas_chrome(args, parser)
    elif args.command == "model-allowance":
        from atlas import config

        config.save_model_allowance(used_up=args.state == "used-up")
    elif args.command == "token":
        from atlas.api import auth

        presented = sys.stdin.readline().strip()
        if not presented:
            parser.exit(2, "atlas token set: no token on stdin\n")
        auth.save_token(presented)
    elif args.command == "setup":
        _setup(args.address, parser)
    elif args.command == "connect":
        from atlas import connect_command

        connect_command.run_command(args.address, parser)
    elif args.command == "model":
        _model()


def _model() -> None:
    """What scripts/install.sh says in place of choosing a model when the profile's chats already
    run on one that works: the user's plan with its program on this computer, else their own key
    that wasn't refused, while no model problem is raised (`model_holds.raised`). Nothing when
    none does, so the installer says how to choose one."""
    from contextlib import closing

    from atlas.harness import claude_subscription, codex_subscription, subscription_choice
    from atlas.model_providers import provider
    from atlas.store import db, model_holds, model_keys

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


def _setup(address: str, parser: argparse.ArgumentParser) -> None:
    """A self-hosted Atlas: a new token for this profile, and client.json marking the server as
    the user's own engine, so the app connects with no Esoteria sign-in and leaves out what only
    Esoteria's gateway backs. A token from before stops working."""
    import secrets

    from atlas.api import auth
    from atlas.connect_command import web_address
    from atlas.integrations.tokens import write_private

    server_url = web_address(address)
    if server_url is None:
        parser.exit(2, f"atlas setup: {address!r} isn't a web address (http://host:port)\n")
    token = secrets.token_urlsafe(32)
    auth.save_token(token)
    write_private(
        paths.client_file(), {"server_url": server_url, "token": token, "self_hosted": True}
    )
    print(f"The desktop app on this computer now connects to {server_url}.")
    print("An app still on an earlier key is signed out until it has this file.")
    print(
        "For an app on another computer: start atlas serve with --host set to an address it can "
        "reach, then run atlas connect with --address to match and paste its code in that app."
    )


def _cloud_computer(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    from atlas.integrations.cloud_computer import cloud_computer_from_config, save_cloud_computer

    if args.action == "challenges":
        import asyncio

        from atlas.challenges_command import print_challenges
        from atlas.integrations.cloud_computer_config import whole_cloud_computer

        # Atlas's Chrome keeps no challenge counts; only a whole cloud computer does.
        asyncio.run(print_challenges(whole_cloud_computer(cloud_computer_from_config())))
        return
    if args.action == "docker":
        from atlas.cloud_computer_docker import SetupError, run_in_docker

        try:
            address = run_in_docker(
                port=args.port, publish=args.publish, say=lambda line: print(line, flush=True)
            )
        except SetupError as failed:
            parser.exit(1, f"atlas cloud-computer docker: {failed}\n")
        print(f"Atlas's cloud computer runs in Docker at {address}, and this profile uses it.")
        print("Restart atlas serve if it is running, so it connects.")
        return
    try:
        save_cloud_computer(args.address, sys.stdin.readline().strip())
    except ValueError as refused:
        parser.exit(2, f"atlas cloud-computer set: {refused}\n")


def _atlas_chrome(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    if args.action == "off":
        from atlas.browsing_place import forget_atlas_chrome

        forget_atlas_chrome()
        print("This profile browses with no Atlas's Chrome until `atlas chrome set-up` again.")
        return

    from atlas.browsing_place import ChromeCantStart, note_chrome_cant_start
    from atlas.integrations.cloud_computer_config import set_up_atlas_chrome

    if args.action == "cant-start":
        note_chrome_cant_start(ChromeCantStart(args.why, args.fix, args.run or None))
        return
    try:
        address = set_up_atlas_chrome(args.port)
    except ValueError as refused:
        parser.exit(2, f"atlas chrome set-up: {refused}\n")
    print(f"This profile browses with Atlas's Chrome at {address}.")
    print(f"Start its service with --key-hash-file {paths.atlas_chrome_dir() / 'key.sha256'}.")


def _serve(args: argparse.Namespace) -> None:
    """The profile's engine, with all of Atlas's own work."""
    from atlas import config, log_lines
    from atlas.api import engine_stop
    from atlas.api.app import create_app
    from atlas.api.own_work import ALL_OWN_WORK
    from atlas.integrations.outbound_watchdog import systemd_watchdog

    if args.profile:
        config.serve_as(args.profile)
    # The engine's own lines (connected, refreshed, executed a card) go to the journal.
    log_lines.configure(profile=config.profile_name())
    # systemd's watchdog aborts a hung engine (SIGABRT): every thread's stack reaches the journal.
    faulthandler.enable()
    app = create_app(
        profile=args.profile,
        observe_sources=True,
        discover_mail=True,
        own_work=ALL_OWN_WORK,
        systemd=systemd_watchdog(),
    )
    # No access log: a sign-in's return carries its one-time code in the query string.
    where = {"uds": args.uds} if args.uds else {"host": args.host, "port": args.port}
    engine_stop.serve(app, lambda: app.state.yield_runs(), access_log=False, **where)


async def _worker_watched(worker: "Worker", providers: "Providers", clock: "Clock") -> None:
    """The worker's looks, and under systemd's watchdog the outbound check beside them, which pings
    it while the worker's providers still reach out (`atlas.integrations.outbound_watchdog`)."""
    import asyncio
    from datetime import timedelta

    from atlas.integrations import outbound_watchdog

    systemd = outbound_watchdog.systemd_watchdog()
    if systemd is None:
        await worker.run()
        return
    watchdog = outbound_watchdog.watchdog_for(
        systemd, providers, clock, outbound_watchdog.outbound_check()
    )

    def wait(seconds: float) -> Awaitable[None]:
        return clock.sleep_until(clock() + timedelta(seconds=seconds))

    await asyncio.gather(worker.run(), outbound_watchdog.keep_watching(watchdog, wait))


# The commands this module adds itself.
BUILTIN_COMMANDS = frozenset(
    {
        "serve",
        "worker",
        "migrate",
        "compact",
        "forget-everything",
        "cache",
        "cost",
        "lessons",
        "rolodex",
        "retire",
        "token",
        "setup",
        "connect",
        "model-allowance",
        "langfuse",
        "guest-week",
        "cloud-computer",
        "chrome",
    }
)


def _parser(argv: Sequence[str] = ()) -> argparse.ArgumentParser:
    """The `atlas` command and its subcommands: of those `COMMAND_MODULES` add, the one `argv`
    names, none for a command of this module's own, or all of them when it names neither first
    (`atlas`, `atlas --help`, a typo), so its help and its error list every command."""
    first = next((arg for arg in argv if not arg.startswith("-")), None)
    wanted: set[str] = set(COMMAND_MODULES)
    if first in BUILTIN_COMMANDS:
        wanted = set()
    elif first is not None and first in COMMAND_MODULES:
        wanted = {first}
    parser = argparse.ArgumentParser(prog="atlas")
    commands = parser.add_subparsers(dest="command", required=True)

    def own(*names: str) -> None:
        for name in names:
            if name in wanted:
                module, adds = COMMAND_MODULES[name]
                getattr(importlib.import_module(module), adds)(commands)

    own("linear-event", "slack-event", "graph-event", "instantly-workspace")
    serve = commands.add_parser("serve", help="run this profile's API")
    # Loopback or a Unix socket only: the gateway is the one public door.
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8700)
    serve.add_argument("--uds", help="listen on this Unix socket instead of a port")
    serve.add_argument(
        "--profile", help="the profile's name in the gateway registry (default: config.yaml's)"
    )
    commands.add_parser("worker", help="run this profile's jobs as they come due")
    commands.add_parser("migrate", help="bring this profile's database up to date")
    commands.add_parser(
        "compact",
        help="give the database's free pages back to the disk (its engine and worker stopped)",
    )
    forget = commands.add_parser(
        "forget-everything",
        help="Forget everything, as the app's button does (its engine and worker stopped)",
    )
    forget.add_argument(
        "--next-tester",
        action="store_true",
        help="Atlas's own past work and every brief and file it made too: a test profile reset "
        "for its next tester",
    )
    own("trace", "rerun", "prompt", "model-balance", "model-ready")
    _reports(commands)
    rolodex = commands.add_parser("rolodex", help="this profile's Rolodex")
    rolodex.add_subparsers(dest="action", required=True).add_parser(
        "accuracy", help="how accurate the claims lint checked are: correct, out of date, made up"
    )
    commands.add_parser(
        "retire", help="stop archived task work after the profile service is stopped"
    )
    token = commands.add_parser("token", help="this profile's token")
    token.add_subparsers(dest="action", required=True).add_parser(
        "set", help="make the token on stdin this profile's token (only its hash is kept)"
    )
    setup = commands.add_parser(
        "setup",
        help="connect the desktop app on this computer to this engine, with no Esoteria sign-in "
        "(a new token, written to client.json)",
    )
    setup.add_argument(
        "--address",
        default="http://127.0.0.1:8700",
        help="where the app reaches this engine (default: atlas serve's own address)",
    )
    connect = commands.add_parser(
        "connect",
        help="print the connect code that connects the Atlas app on another computer to this "
        "engine (a secret: it holds this profile's token)",
    )
    connect.add_argument(
        "--address",
        help="how that computer reaches this engine, such as http://192.168.1.20:8700 (default: "
        "the address the app on this computer uses)",
    )
    commands.add_parser(
        "model",
        help="say which model this profile's chats already run on, when it works (the installer's "
        "line in place of choosing one); nothing when none does",
    )
    _add_guest_commands(commands)
    langfuse = commands.add_parser("langfuse", help="copy this profile's Traces to your Langfuse")
    langfuse_actions = langfuse.add_subparsers(dest="action", required=True)
    langfuse_actions.add_parser(
        "set", help="copy them to the Langfuse at this address, its project's keys on stdin"
    ).add_argument("address", help="such as https://cloud.langfuse.com or http://127.0.0.1:3000")
    langfuse_actions.add_parser("off", help="stop copying them; what Langfuse holds stays there")
    langfuse_actions.add_parser(
        "check", help="prove what Atlas relies on in that Langfuse with a canary run"
    )
    _add_cloud_computer_command(commands)
    return parser


class _Commands(Protocol):
    def add_parser(self, name: str, *, help: str) -> argparse.ArgumentParser: ...


def _reports(commands: _Commands) -> None:
    """The commands that read or set what this profile's database holds about Atlas's own work:
    the cache and cost reports, and the Lessons review made due now."""
    cache = commands.add_parser(
        "cache", help="how much of the input sent to the model came from the prompt cache"
    )
    cache.add_argument("--days", type=int, default=7, help="over the last this many days")
    cost = commands.add_parser(
        "cost",
        help="what runs cost per completed run, by source and billing type, and each tool's use",
    )
    cost.add_argument("--days", type=int, default=7, help="over the last this many days")
    lessons = commands.add_parser("lessons", help="this profile's LESSONS.md")
    lessons.add_subparsers(dest="action", required=True).add_parser(
        "review", help="run the weekly Lessons review now, in the running engine"
    )


def _add_cloud_computer_command(commands: "CommandParsers") -> None:
    """`atlas cloud-computer`: set, challenges and docker; and `atlas chrome`: set-up, and
    cant-start, the installer's note of why its Chrome can't start."""
    cloud_computer = commands.add_parser("cloud-computer", help="this profile's cloud computer")
    cloud_actions = cloud_computer.add_subparsers(dest="action", required=True)
    cloud_actions.add_parser(
        "set", help="its address, and its key on stdin (profilectl, as the profile's user)"
    ).add_argument("address", help="such as http://10.0.1.23:8790")
    cloud_actions.add_parser(
        "challenges",
        help="its challenge counts by day, site, kind and route, newest day first; never wakes it",
    )
    docker = cloud_actions.add_parser(
        "docker",
        help="a self-hosted Atlas's cloud computer in Docker on this computer, no AWS: makes or "
        "starts it, gives it a new key and points this profile's engine at it",
    )
    docker.add_argument("--port", type=int, default=18790, help="the port it is published on")
    docker.add_argument(
        "--publish", default="127.0.0.1", help="the address it is published on (this computer's)"
    )
    chrome = commands.add_parser(
        "chrome", help="Atlas's Chrome: a self-hosted Atlas's own browser on this computer"
    )
    actions = chrome.add_subparsers(dest="action", required=True)
    actions.add_parser(
        "set-up",
        help="its key (made once), the key's hash for its service and the address this "
        "profile's engine reaches it at; running it again changes nothing but the port",
    ).add_argument("--port", type=int, required=True, help="the port its service listens on")
    cant_start = actions.add_parser(
        "cant-start",
        help="why it can't start, for the app to say until set-up runs (the installer's)",
    )
    cant_start.add_argument("--why", required=True, help='why, such as "AppArmor stops it"')
    cant_start.add_argument("--fix", required=True, help="what the user does about it")
    cant_start.add_argument("--run", default="", help="the command that fixes it, if one does")
    actions.add_parser(
        "off",
        help="the engine browses with no Atlas's Chrome (its key and profile kept), as the "
        "installer says when its Chrome can't start; set-up names it again",
    )


def _add_guest_commands(commands: "CommandParsers") -> None:
    """The commands the builder runs as the profile's user to tell it of an invited guest's
    free week: its Model allowance, and when the week started."""
    commands.add_parser(
        "model-allowance",
        help="whether this invited guest's Model allowance is used up (the builder, as the"
        " profile's user)",
    ).add_argument("state", choices=("used-up", "lifted"))
    guest_week = commands.add_parser(
        "guest-week",
        help="its user is an invited guest: when their free week started (the builder)",
    )
    guest_week.add_argument("started_at", type=float, help="Unix seconds")
    guest_week.add_argument("--paid-at", type=float, help="when they paid for Atlas, Unix seconds")
