"""The atlas CLI: profile API, worker, migration, compaction, Forget everything, retirement, runs'
Traces and Reruns, the cache report, the prompt a kind of run sends, the Rolodex's accuracy and the
cloud computer's setup and challenge counts.
A command loads only the modules it runs."""

import argparse
import contextlib
import faulthandler
import importlib
import sys
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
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
    "trace": ("atlas.trace_command", "add_command"),
    "rerun": ("atlas.rerun_command", "add_command"),
    "prompt": ("atlas.prompt_command", "add_command"),
    "relay": ("atlas.relay_command", "add_command"),
    "model-balance": ("atlas.model_balance", "add_command"),
    "model-ready": ("atlas.model_balance", "add_ready_command"),
    "doctor": ("atlas.doctor_command", "add_command"),
    "model": ("atlas.model_command", "add_command"),
    "service": ("atlas.service_command", "add_command"),
    "export": ("atlas.transfer_command", "add_export_command"),
    "import": ("atlas.transfer_command", "add_import_command"),
    "attention": ("atlas.attention_command", "add_command"),
    "playbooks": ("atlas.playbooks_command", "add_command"),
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


def _configure_windows_stdio() -> None:
    if sys.platform != "win32":
        return
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            with contextlib.suppress(OSError, ValueError):
                reconfigure(encoding="utf-8", errors="replace")


def main(argv: Sequence[str] | None = None) -> None:
    _configure_windows_stdio()
    credential_logging.install()
    given = list(sys.argv[1:] if argv is None else argv)
    parser = _parser(given)
    args = parser.parse_args(given)
    if args.command in COMMAND_MODULES:
        _own_command(args, parser)
    else:
        _builtin(args, parser)


_CLOCK_COMMANDS = frozenset({"slack-event", "graph-event", "export"})
_TIMESTAMP_COMMANDS = frozenset({"model", "attention", "playbooks"})
_PARSER_ONLY_RUNNERS: dict[str, tuple[str, str]] = {
    "model-ready": ("atlas.model_balance", "run_ready"),
}


def _own_command(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    command: str = args.command
    if command in _PARSER_ONLY_RUNNERS:
        module_name, runner = _PARSER_ONLY_RUNNERS[command]
        getattr(importlib.import_module(module_name), runner)(parser)
        return
    module_name, _ = COMMAND_MODULES[command]
    run = importlib.import_module(module_name).run_command
    if command in _CLOCK_COMMANDS:
        from datetime import UTC, datetime

        run(args, parser, lambda: datetime.now(UTC))  # noqa: TID251 - a developer command, stamped with real time
    elif command in _TIMESTAMP_COMMANDS:
        from datetime import UTC, datetime

        now = datetime.now(UTC).timestamp()  # noqa: TID251 - a CLI command, stamped with real time
        run(args, parser, now=now)
    else:
        run(args, parser)


def _builtin(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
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
        from atlas.vault_key_needed import refuse_without_vault_key

        refuse_without_vault_key()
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
    elif args.command == "gateway":
        import uvicorn

        from atlas import log_lines
        from atlas.gateway.gateway import create_gateway

        log_lines.configure(profile="gateway")
        uvicorn.run(
            create_gateway(args.registry, args.sockets, args.accounts),
            uds=args.uds,
            access_log=False,
        )
    elif args.command == "machines":
        import asyncio

        # Imported only here: boto3 is the broker's alone, kept out of every profile's process.
        from atlas import log_lines
        from atlas.machines import service

        log_lines.configure(profile="machines")
        asyncio.run(service.run(args.release))
    elif args.command == "routes":
        import asyncio

        from atlas import log_lines
        from atlas.routes import service as routes_service

        log_lines.configure(profile="routes")
        asyncio.run(routes_service.run())
    else:
        _profile_command(args, parser)


def _profile_command(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    from contextlib import closing

    from atlas.store import db

    if args.command == "retire":
        import time

        from atlas.store import retirement

        connection = db.connect()
        try:
            retirement.retire(connection, now=time.time())  # noqa: TID251 - a developer command, stamped with real time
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
    elif args.command == "emergency-stop":
        _emergency_stop(args)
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
        _token(args, parser)
    elif args.command == "setup":
        _setup(args.address, parser)
    elif args.command == "connect":
        from atlas import connect_command

        connect_command.run_command(
            args.address,
            parser,
            new_token=args.new,
            device_name=args.name,
            tailscale=args.tailscale,
            ssh=args.ssh,
        )


def _emergency_stop(args: argparse.Namespace) -> None:
    import time
    from contextlib import closing

    from atlas.store import db, emergency_stop, spend_limits

    now = time.time()  # noqa: TID251 - a CLI command, stamped with real time
    with closing(db.connect()) as connection:
        if args.status:
            state = emergency_stop.status(connection)
            snap = spend_limits.snapshot(connection, now=now)
            print(f"Emergency stop: {'ACTIVE' if state.active else 'inactive'}")
            if state.active and state.reason:
                print(f"Reason: {state.reason}")
            if state.active and state.engaged_by:
                print(f"Engaged by: {state.engaged_by}")
            hourly_cap = (
                f"${snap.hourly_cap_usd:.2f}" if snap.hourly_cap_usd is not None else "unlimited"
            )
            daily_cap = (
                f"${snap.daily_cap_usd:.2f}" if snap.daily_cap_usd is not None else "unlimited"
            )
            print(f"Hourly spend (rolling 1h): ${snap.hourly_spent_usd:.2f} / {hourly_cap}")
            print(f"Daily spend (rolling 24h): ${snap.daily_spent_usd:.2f} / {daily_cap}")
            return
        if args.resume:
            emergency_stop.release(connection, now=now)
            print("Emergency stop released. Atlas can accept new work again.")
            return
        state, stopped_ids = emergency_stop.engage(
            connection, reason=args.reason, engaged_by="cli", now=now
        )
        suffix = f" ({state.reason})" if state.reason else ""
        print(f"Emergency stop ENGAGED{suffix}. Stopped {len(stopped_ids)} task(s).")


def _token(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    from atlas import profile_tokens

    if args.action == "set":
        presented = sys.stdin.readline().strip()
        if not presented:
            parser.exit(2, "atlas token set: no token on stdin\n")
        profile_tokens.save_token(presented)
    elif args.action == "list":
        tokens = profile_tokens.list_device_tokens()
        if not tokens:
            print("No per-device tokens.")
            return
        for record in tokens:
            when = f"  ({record.created_at})" if record.created_at else ""
            print(f"{record.id}  {record.name}{when}")
    elif args.action == "create":
        record, raw = profile_tokens.create_device_token(args.name)
        print(f"id: {record.id}")
        print(f"name: {record.name}")
        print(f"token: {raw}")
    elif args.action == "revoke":
        removed = profile_tokens.revoke_device_token(args.token_id)
        if removed is None:
            parser.exit(1, f"atlas token revoke: no token matching {args.token_id!r}\n")
        print(f"Revoked token {removed.id} ({removed.name}).")


def _setup(address: str, parser: argparse.ArgumentParser) -> None:
    import secrets

    from atlas.api import auth
    from atlas.connect_command import web_address
    from atlas.integrations.tokens import write_plain

    server_url = web_address(address)
    if server_url is None:
        parser.exit(2, f"atlas setup: {address!r} isn't a web address (http://host:port)\n")
    token = secrets.token_urlsafe(32)
    auth.save_token(token)
    write_plain(
        paths.client_file(), {"server_url": server_url, "token": token, "self_hosted": True}
    )
    print(f"The desktop app on this computer now connects to {server_url}.")
    print(
        "An app still on an earlier key is signed out when it next connects, and stays so until "
        "it has this file."
    )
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
    if args.action == "smolvm":
        _cloud_computer_smolvm(args, parser)
        return
    try:
        save_cloud_computer(args.address, sys.stdin.readline().strip())
    except ValueError as refused:
        parser.exit(2, f"atlas cloud-computer set: {refused}\n")


def _say_line(line: str) -> None:
    print(line, flush=True)


def _print_smolvm_status() -> None:
    from atlas.cloud_computer_smolvm import smolvm_status

    summary = smolvm_status()
    if summary is None:
        print("Atlas's smolvm cloud computer has not been created yet.")
        return
    label = "running" if summary.is_running else "paused" if summary.is_paused else "stopped"
    addr = f"http://127.0.0.1:{summary.host_port}" if summary.host_port else "none"
    print(f"smolvm cloud computer: {label} (address={addr}, image={summary.image})")


def _run_smolvm_action(args: argparse.Namespace) -> None:
    from atlas.cloud_computer_smolvm import (
        SmolvmOptions,
        run_in_smolvm,
        smolvm_checkpoint,
        smolvm_pause,
        smolvm_remove,
        smolvm_resume,
        smolvm_rewind,
        smolvm_stop,
    )

    sub = args.smolvm_action or "up"
    simple: dict[str, tuple[Callable[[], None], str]] = {
        "stop": (smolvm_stop, "Atlas's smolvm cloud computer is stopped."),
        "pause": (smolvm_pause, "Atlas's smolvm cloud computer is paused."),
        "resume": (smolvm_resume, "Atlas's smolvm cloud computer is resumed."),
        "remove": (smolvm_remove, "Removed Atlas's smolvm cloud computer."),
    }
    if sub in simple:
        fn, message = simple[sub]
        fn()
        print(message)
        return
    if sub == "status":
        _print_smolvm_status()
        return
    if sub == "checkpoint":
        output = smolvm_checkpoint(args.checkpoint_name, say=_say_line)
        print(f"Saved smolvm checkpoint `{args.checkpoint_name}` at {output}.")
        return
    if sub == "rewind":
        address = smolvm_rewind(args.checkpoint_name, port=args.port, say=_say_line)
        print(f"Rewound smolvm cloud computer to `{args.checkpoint_name}` at {address}.")
        print("Restart atlas serve if it is running, so it connects.")
        return
    opts = SmolvmOptions(port=args.port, image=args.image, storage_gb=args.storage)
    address = run_in_smolvm(options=opts, say=_say_line)
    print(f"Atlas's cloud computer runs in smolvm at {address}, and this profile uses it.")
    print("Restart atlas serve if it is running, so it connects.")


def _cloud_computer_smolvm(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    from atlas.cloud_computer_smolvm import SetupError

    try:
        _run_smolvm_action(args)
    except SetupError as failed:
        parser.exit(1, f"atlas cloud-computer smolvm: {failed}\n")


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
    from atlas import config
    from atlas.vault_key_needed import refuse_without_vault_key

    if args.profile:
        config.serve_as(args.profile)
    # Before the engine's code loads, which takes seconds: a refusal says why at once, and an
    # engine that will start takes an earlier refusal's words off the app's screen at once.
    refuse_without_vault_key()

    from atlas import log_lines
    from atlas.api import engine_stop
    from atlas.api.app import create_app
    from atlas.api.own_work import ALL_OWN_WORK
    from atlas.integrations.outbound_watchdog import systemd_watchdog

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


BUILTIN_COMMANDS = frozenset(
    {
        "serve",
        "worker",
        "migrate",
        "compact",
        "forget-everything",
        "emergency-stop",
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
        "gateway",
        "machines",
        "routes",
    }
)


def _parser(argv: Sequence[str] = ()) -> argparse.ArgumentParser:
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

    own("linear-event", "slack-event", "graph-event", "relay")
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
    stop = commands.add_parser(
        "emergency-stop",
        help="immediately halt all active and queued work across restarts, or inspect/resume",
    )
    stop.add_argument("--reason", default="", help="why the emergency stop is being engaged")
    stop_mode = stop.add_mutually_exclusive_group()
    stop_mode.add_argument(
        "--resume",
        action="store_true",
        help="release an active emergency stop so Atlas can accept work again",
    )
    stop_mode.add_argument(
        "--status",
        action="store_true",
        help="show emergency stop state and rolling hourly/daily spend against configured caps",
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
    _add_token_and_connect_commands(commands)
    own("doctor", "model", "service", "export", "import", "attention", "playbooks")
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
    gateway = commands.add_parser("gateway", help="run the server's public door")
    gateway.add_argument("--registry", type=Path, default=paths.GATEWAY_REGISTRY)
    gateway.add_argument("--sockets", type=Path, default=paths.PROFILE_SOCKETS)
    gateway.add_argument("--accounts", type=Path, default=paths.GATEWAY_ACCOUNTS)
    gateway.add_argument("--uds", default=str(paths.GATEWAY_SOCKET))
    machines = commands.add_parser("machines", help="run the server's machine broker (root)")
    machines.add_argument("--release", type=Path, default=paths.LIVE_RELEASE)
    commands.add_parser("routes", help="run the server's route broker (root)")
    return parser


class _Commands(Protocol):
    def add_parser(self, name: str, *, help: str) -> argparse.ArgumentParser: ...


def _reports(commands: _Commands) -> None:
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
    smolvm = cloud_actions.add_parser(
        "smolvm",
        help="a self-hosted Atlas's cloud computer in a hardware-isolated smolvm microVM, no "
        "Docker or AWS: makes or starts it, gives it a new key and points this profile at it",
    )
    smolvm.add_argument("--port", type=int, default=18790, help="the localhost port it listens on")
    smolvm.add_argument(
        "--image", default="debian:13-slim", help="base OCI image or local tar archive"
    )
    smolvm.add_argument(
        "--storage", type=int, default=30, help="microVM storage disk size in GiB (minimum 10)"
    )
    smolvm_actions = smolvm.add_subparsers(dest="smolvm_action")
    smolvm_actions.add_parser("status", help="show the smolvm cloud computer's current state")
    smolvm_actions.add_parser("stop", help="stop the running smolvm cloud computer")
    smolvm_actions.add_parser("pause", help="save RAM and disk durably and stop the microVM")
    smolvm_actions.add_parser("resume", help="resume a paused smolvm cloud computer")
    smolvm_actions.add_parser("remove", help="stop and delete the smolvm cloud computer")
    ckpt = smolvm_actions.add_parser("checkpoint", help="save a named incremental checkpoint")
    ckpt.add_argument("checkpoint_name", help="checkpoint name (letters, digits, ., _, -)")
    rewind = smolvm_actions.add_parser(
        "rewind", help="restore from a named checkpoint, rotate its key and reconnect"
    )
    rewind.add_argument("checkpoint_name", help="checkpoint name to restore")
    rewind.add_argument("--port", type=int, default=18790, help="the localhost port it listens on")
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


def _add_token_and_connect_commands(commands: "CommandParsers") -> None:
    token = commands.add_parser("token", help="this profile's tokens")
    token_actions = token.add_subparsers(dest="action", required=True)
    token_actions.add_parser(
        "set", help="make the token on stdin this profile's token (only its hash is kept)"
    )
    token_actions.add_parser("list", help="list active per-device tokens")
    token_create = token_actions.add_parser("create", help="mint a new per-device token")
    token_create.add_argument("--name", default="device", help="label for the device")
    token_revoke = token_actions.add_parser("revoke", help="revoke a per-device token by id")
    token_revoke.add_argument("token_id", help="token id from `atlas token list`")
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
        "engine (a secret: it holds a profile token)",
    )
    connect.add_argument(
        "--address",
        help="how that computer reaches this engine, such as http://192.168.1.20:8700 (default: "
        "the address the app on this computer uses)",
    )
    connect.add_argument(
        "--new",
        action="store_true",
        help="mint a dedicated per-device token instead of sharing this computer's token",
    )
    connect.add_argument(
        "--name",
        help="device label when used with --new (e.g. 'Work laptop')",
    )
    connect.add_argument(
        "--tailscale",
        action="store_true",
        help="use this computer's Tailscale IPv4 address automatically",
    )
    connect.add_argument(
        "--ssh",
        action="store_true",
        help="print an SSH local-port-forward command and loopback connect code",
    )


def _add_guest_commands(commands: "CommandParsers") -> None:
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
