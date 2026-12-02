#!/usr/bin/env python3
"""Installed task desktops expose real Files/Editor apps and keep Terminal capture private."""

import argparse
import re
import subprocess
import time
from collections.abc import Callable


def running_terminals() -> int:
    """Count the actual terminal user processes for dock/Hand back conformance."""
    found = subprocess.run(
        ["pgrep", "-u", "cc-terminal", "-x", "xfce4-terminal"], capture_output=True
    )
    return len(found.stdout.split())


def what_the_audit_sees(identity: str) -> dict[str, object]:
    """The task display's listed windows, and what the accessibility audit finds for Mousepad and
    Thunar, now: the capture audit checks both (`Computer.verify_surface`)."""
    from run import native_fixture_metadata, task_display

    _, environment = task_display(identity)

    def xprop(*arguments: str) -> str:
        return subprocess.run(
            ["xprop", *arguments], env=environment, capture_output=True, text=True, check=False
        ).stdout

    listed = re.findall(r"0x[0-9a-f]+", xprop("-root", "_NET_CLIENT_LIST"))
    return {
        "windows": [xprop("-id", window, "WM_CLASS").strip() for window in listed],
        **{app: native_fixture_metadata(identity, app) for app in ("mousepad", "thunar")},
    }


def verify_desktop(ask: Callable[..., tuple[int, dict[str, object]]], key: str) -> None:
    """Launch real task-owned apps through HTTP; no private pixels or entry values are retained."""
    identity = f"desktop-appearance-{time.time_ns()}"
    owner = {"session_id": identity, "task_id": identity, "epoch": 1, "trigger": "chat"}
    ask("/tasks/claim", owner, key, expect=200)
    try:
        ask("/browser/navigate", {**owner, "url": "https://example.com"}, key, expect=200)
        refused = ask("/computer/observe", owner, key, expect=400)[1]
        assert refused.get("surface") == "browser", refused
        assert "jpeg_base64" not in refused and "observation_id" not in refused
        loader = (
            "import gi; gi.require_version('GdkPixbuf', '2.0'); "
            "from gi.repository import GdkPixbuf; "
            "p = GdkPixbuf.Pixbuf.new_from_file("
            "'/usr/share/icons/Papirus/48x48/places/folder.svg'); "
            "assert p.get_width() == 48 and p.get_height() == 48"
        )
        command = {**owner, "command": f'python3 -c "{loader}"', "timeout": 30}
        loaded = ask("/terminal/run", command, key, expect=200)[1]
        assert loaded["exit_code"] == 0, loaded
        ask("/computer/open", {**owner, "app": "files", "path": "work/"}, key, expect=200)
        seen = ask("/computer/observe", owner, key, expect=200)[1]
        assert str(seen["window_class"]).lower() == "thunar", seen["window_class"]
        assert seen["jpeg_base64"] and seen["width"] == 1920 and seen["height"] == 1200
        close = {
            **owner,
            "observation_id": seen["observation_id"],
            "action": "key",
            "key": "alt+F4",
        }
        ask("/computer/action", close, key, expect=200)
        ask("/computer/open", {**owner, "app": "editor"}, key, expect=200)
        status, seen = ask("/computer/observe", owner, key)
        # CI saw this look refused as a protected surface, never reproduced off CI (ticket 12):
        # what the audit finds now, and whether a second look is refused, name the cause.
        assert status == 200, {
            "status": status,
            "answer": seen,
            "audit now": what_the_audit_sees(identity),
            "second look": ask("/computer/observe", owner, key)[0],
        }
        assert str(seen["window_class"]).lower() == "mousepad", seen["window_class"]
        ask("/computer/open", {**owner, "app": "terminal"}, key, expect=200)
        refused = ask("/computer/observe", owner, key, expect=400)[1]
        assert "terminal" in str(refused).lower(), refused
        refused = ask("/computer/screenshot", owner, key, expect=409)[1]
        assert "unverifiable" in str(refused).lower(), refused
    finally:
        ask("/tasks/delete", owner, key, expect=200)


def main() -> None:
    from run import ask, wait_for_service

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", required=True)
    key = parser.parse_args().key
    wait_for_service(key)
    verify_desktop(ask, key)
    print("ok    native Thunar, Mousepad and private Xfce Terminal on a task-owned desktop")


if __name__ == "__main__":
    main()
