"""The `cloud-computer` command: `serve`, `terminal-runner` and `launch <app>`."""

import argparse
import contextlib
import os
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cloud_computer.this_computer import ThisComputer

RELEASE_FILE = Path(__file__).resolve().parent.parent / "RELEASE"
DESKTOP = Path("/opt/cloud-computer/infra/desktop")


# Measured on a 4 GB machine (docs/adr/2026-10-21-browser-capacity-follows-the-machines-memory.md).
_KEPT_FOR_THE_REST = 1024**3
_EACH_BROWSER = 1.5 * 1024**3


def _physical_memory_bytes() -> int:
    if hasattr(os, "sysconf"):
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class MemoryStatusEx(ctypes.Structure):
            _fields_ = [
                ("dwLength", wintypes.DWORD),
                ("dwMemoryLoad", wintypes.DWORD),
                ("ullTotalPhys", ctypes.c_uint64),
                ("ullAvailPhys", ctypes.c_uint64),
                ("ullTotalPageFile", ctypes.c_uint64),
                ("ullAvailPageFile", ctypes.c_uint64),
                ("ullTotalVirtual", ctypes.c_uint64),
                ("ullAvailVirtual", ctypes.c_uint64),
                ("ullAvailExtendedVirtual", ctypes.c_uint64),
            ]

        status = MemoryStatusEx(dwLength=ctypes.sizeof(MemoryStatusEx))
        if ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(status)):
            return int(status.ullTotalPhys)
    return 4 * 1024**3


def browser_limit(given: str, *, memory: int | None = None) -> int:
    """`given` as a number from 1 to 8, or for "auto" one browser per 1.5 GiB of `memory` (the
    machine's, by default) once 1 GiB is kept for the rest, from two to eight."""
    if given != "auto":
        if not given.isdigit() or not 1 <= int(given) <= 8:
            raise argparse.ArgumentTypeError("give a number from 1 to 8, or auto")
        return int(given)
    total = memory if memory is not None else _physical_memory_bytes()
    return max(2, min(8, int((total - _KEPT_FOR_THE_REST) // _EACH_BROWSER)))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="cloud-computer")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="run Chrome and answer the rep's profile")
    serve.add_argument("--data-dir", type=Path, required=True, help="the data disk's folder")
    serve.add_argument(
        "--key-hash-file",
        type=Path,
        required=True,
        help="the SHA-256 of the cloud computer's key, in hex",
    )
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8790)
    serve.add_argument("--headless", action="store_true", help="no screen (tests, development)")
    serve.add_argument(
        "--this-computer",
        action="store_true",
        help="Atlas's Chrome on the user's own computer: browser only, headless, public sites",
    )
    serve.add_argument(
        "--allow-private-networks",
        action="store_true",
        help="with --this-computer, Chrome may open private networks' addresses too",
    )
    serve.add_argument(
        "--browser-limit",
        type=browser_limit,
        default=4,
        help="task browsers kept at once, 1 to 8, or auto: from the machine's memory",
    )
    serve.add_argument("--chrome", type=Path, help="the Chrome to run; default: the installed one")
    serve.add_argument(
        "--terminal-socket", type=Path, help="the terminal runner's socket; default: in-process"
    )
    serve.add_argument(
        "--screen-socket", type=Path, help="the virtual screen's socket; default: no Screen"
    )
    serve.add_argument(
        "--desktop",
        type=Path,
        default=DESKTOP,
        help="the wallpaper and dock for each task display; none when the folder is absent",
    )
    serve.add_argument(
        "--web-bot-auth-file",
        type=Path,
        help="Atlas's request-signing key and key directory (JSON); none: Chrome signs nothing",
    )
    serve.add_argument(
        "--release-file",
        type=Path,
        default=RELEASE_FILE,
        help="the release stamp this runs (the server put it beside the project)",
    )
    runner = commands.add_parser(
        "terminal-runner", help="run Atlas's commands, as the terminal's own user"
    )
    runner.add_argument("--socket", type=Path, required=True)
    runner.add_argument("--work", type=Path, required=True, help="the work folder")
    runner.add_argument(
        "--sandbox", action="store_true", help="require task-only filesystem namespaces"
    )
    launch = commands.add_parser("launch", help="ask the service for an app (a dock button)")
    launch.add_argument("app")
    arguments = parser.parse_args(argv)
    if arguments.command == "launch":
        _launch(arguments.app)
        return
    if arguments.command == "terminal-runner":
        from cloud_computer.terminal import run_runner

        run_runner(arguments.socket, arguments.work, sandbox=arguments.sandbox)
        return
    _serve(parser, arguments)


def _serve(parser: argparse.ArgumentParser, arguments: argparse.Namespace) -> None:
    here = _this_computer(parser, arguments)
    import uvicorn

    from cloud_computer import log_lines
    from cloud_computer.app import create_app
    from cloud_computer.browsing_place import CloudExit
    from cloud_computer.web_bot_auth import Signer

    restore_logging = log_lines.configure()
    try:
        app = create_app(
            data_dir=arguments.data_dir,
            key_hash=arguments.key_hash_file.read_text().strip(),
            headless=arguments.headless,
            chrome=arguments.chrome,
            terminal_socket=arguments.terminal_socket,
            screen_socket=arguments.screen_socket,
            browser_limit=arguments.browser_limit,
            release=_release(arguments.release_file),
            desktop=arguments.desktop if arguments.desktop.is_dir() and not here else None,
            signer=Signer.from_file(arguments.web_bot_auth_file)
            if arguments.web_bot_auth_file
            else None,
            cloud_exit=None if here else CloudExit(),
            this_computer=here,
        )
        uvicorn.run(
            app,
            host=arguments.host,
            port=arguments.port,
            access_log=False,
            log_config=None,
        )
    finally:
        restore_logging()


def _this_computer(
    parser: argparse.ArgumentParser, arguments: argparse.Namespace
) -> "ThisComputer | None":
    from cloud_computer.this_computer import ThisComputer

    if not arguments.this_computer:
        if arguments.allow_private_networks:
            parser.error("--allow-private-networks needs --this-computer")
        return None
    if arguments.terminal_socket or arguments.screen_socket:
        parser.error("--this-computer has no terminal or screen to take a socket for")
    return ThisComputer(private_networks=arguments.allow_private_networks)


def _launch(app: str) -> None:
    from cloud_computer.dock import LAUNCH_SOCKET, ask_launch

    socket = os.environ.get(LAUNCH_SOCKET)
    try:
        reply = (
            ask_launch(Path(socket), app) if socket else "No dock launch socket on this display."
        )
    except OSError:
        reply = "The dock could not reach the cloud computer. Try again."
    if reply != "ok":
        if os.environ.get("DISPLAY"):
            with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                subprocess.run(
                    [
                        "xmessage",
                        "-center",
                        "-title",
                        "Atlas could not open the app",
                        "-buttons",
                        "Close:0",
                        "-default",
                        "Close",
                        "-file",
                        "-",
                    ],
                    input=reply[:400],
                    text=True,
                    check=False,
                    timeout=120,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
        sys.exit(reply)


def _release(file: Path) -> str:
    return file.read_text().strip() if file.is_file() else "development"
