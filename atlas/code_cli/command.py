"""CLI subcommand `atlas code`: interactive terminal coding agent and headless `-p` runner."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Protocol

from atlas.code_cli.client import RpcCallError, resolve_target
from atlas.code_cli.runner import CliOptions, run_cli


class _CommandParsers(Protocol):
    def add_parser(self, name: str, *, help: str) -> argparse.ArgumentParser: ...


def add_command(commands: _CommandParsers) -> None:
    """Register `atlas code` on the CLI subparser table."""
    code = commands.add_parser(
        "code",
        help="start or resume an interactive Atlas Code terminal session (or run one-shot with -p)",
    )
    _add_mode_and_import_options(code)
    _add_model_and_connection_options(code)


def _add_mode_and_import_options(code: argparse.ArgumentParser) -> None:
    code.add_argument(
        "prompt",
        nargs="?",
        help="optional initial prompt (runs one-shot and exits when combined with -p/--print)",
    )
    code.add_argument(
        "-p",
        "--print",
        dest="print_mode",
        action="store_true",
        help="run one prompt non-interactively, stream output, and exit",
    )
    code.add_argument(
        "--json",
        dest="output_json",
        action="store_true",
        help="print machine-readable JSON result (for -p or --list)",
    )
    code.add_argument(
        "-w",
        "--workspace",
        type=Path,
        default=None,
        help="git repository or workspace directory (default: current directory)",
    )
    code.add_argument(
        "--worktree",
        dest="create_worktree",
        action="store_true",
        help="create an isolated sibling git worktree for this session",
    )
    code.add_argument(
        "--worktree-name",
        dest="worktree_name",
        metavar="SLUG",
        default=None,
        help="branch/folder slug for a new isolated worktree (implies --worktree)",
    )
    code.add_argument(
        "-r",
        "--resume",
        nargs="?",
        const="__latest__",
        default=None,
        metavar="SESSION_ID",
        help="resume an existing Atlas Code session (latest for this workspace if omitted)",
    )
    code.add_argument(
        "--list",
        dest="list_sessions",
        action="store_true",
        help="list recent Atlas Code sessions and exit",
    )
    code.add_argument(
        "--import",
        dest="run_import",
        action="store_true",
        help="import MCP servers, skills, and recent chats from Claude Code, Codex, or Antigravity",
    )
    code.add_argument(
        "--import-source",
        choices=("all", "claude", "codex", "antigravity"),
        default="all",
        help="source to scan when running --import (default: all)",
    )
    code.add_argument(
        "--dry-run",
        dest="dry_run",
        action="store_true",
        help="preview items found by --import without writing changes",
    )


def _add_model_and_connection_options(code: argparse.ArgumentParser) -> None:
    code.add_argument(
        "-m",
        "--model",
        help="writer model override (e.g. gpt-5.4, claude-opus-5-5)",
    )
    code.add_argument(
        "--advisor",
        help="Fusion reviewer model override ('auto', 'off', or model id)",
    )
    code.add_argument(
        "--advisor-effort",
        choices=("low", "medium", "high", "xhigh", "max"),
        help="Fusion reviewer reasoning effort (default: max)",
    )
    code.add_argument(
        "--effort",
        choices=("low", "medium", "high"),
        help="writer reasoning effort override",
    )
    code.add_argument(
        "--approval",
        choices=("plan", "ask", "auto"),
        dest="approval_mode",
        help="approval mode for edits and shell commands (default: ask; auto in -p mode)",
    )
    code.add_argument(
        "-d",
        "--device",
        help="execution machine: 'local', connected device name/id, or ~/.ssh/config host",
    )
    code.add_argument(
        "--harness",
        default="atlas",
        help="coding harness id or alias (default: atlas; e.g. claude, codex, agy, acp:...)",
    )
    code.add_argument(
        "--connect-code",
        help="Atlas connect code (`atlas1_...`) for connecting to a remote engine",
    )
    code.add_argument(
        "--server",
        help="Atlas engine HTTP base URL (default: from the profile's client.json)",
    )
    code.add_argument(
        "--token",
        help="Atlas engine bearer token (default: from the profile's client.json)",
    )
    code.add_argument(
        "--no-color",
        action="store_true",
        help="disable ANSI colors",
    )


def run_command(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Entry point invoked by `atlas.cli` for `atlas code`."""
    try:
        target = resolve_target(
            connect_code=args.connect_code,
            server_url=args.server,
            token=args.token,
        )
    except ValueError as error:
        parser.exit(2, f"atlas code: {error}\n")

    resume_arg: str | None = args.resume
    resume_latest = resume_arg == "__latest__"
    resume_id = None if resume_latest else resume_arg

    raw_wt_name: str | None = args.worktree_name
    worktree_name = raw_wt_name.strip() or None if isinstance(raw_wt_name, str) else None
    create_worktree = bool(args.create_worktree or worktree_name)

    options = CliOptions(
        workspace=(args.workspace or Path.cwd()).resolve(),
        create_worktree=create_worktree,
        worktree_name=worktree_name,
        prompt=args.prompt,
        print_mode=bool(args.print_mode),
        resume=resume_id,
        resume_latest=resume_latest,
        list_sessions=bool(args.list_sessions),
        run_import=bool(args.run_import),
        import_source=str(args.import_source or "all"),
        dry_run=bool(args.dry_run),
        model=args.model,
        advisor=args.advisor,
        advisor_effort=args.advisor_effort,
        effort=args.effort,
        approval_mode=args.approval_mode,
        device=args.device,
        harness=str(args.harness or "atlas"),
        output_json=bool(args.output_json),
        no_color=bool(args.no_color),
    )

    try:
        exit_code = asyncio.run(run_cli(target, options))
    except (ConnectionError, OSError, RpcCallError) as error:
        sys.stderr.write(f"atlas code: {error}\n")
        sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(130)
    if exit_code:
        sys.exit(exit_code)
