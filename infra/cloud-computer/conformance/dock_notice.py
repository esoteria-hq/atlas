"""The dock on a task display: what its launcher answers a button (`press_dock`), the window a
launch brings to the front (`wait_for_front_window`), and the real X message the installed
dock CLI shows when the service refuses a launch (`verify_dock_notice`)."""

import os
import signal
import socket
import subprocess
import time
from pathlib import Path


def verify_dock_notice(root: Path, environment: dict[str, str]) -> None:
    """Use the display's actual private socket while Atlas holds control, then close the notice."""
    environment = {**environment, "CLOUD_COMPUTER_LAUNCH_SOCKET": str(root / "launch.sock")}
    assignments = [
        f"{key}={environment[key]}"
        for key in ("DISPLAY", "XAUTHORITY", "CLOUD_COMPUTER_LAUNCH_SOCKET")
    ]
    process = subprocess.Popen(
        [
            "runuser",
            "-u",
            "cc-browser",
            "--",
            "env",
            *assignments,
            "/opt/cloud-computer/current/.venv/bin/cloud-computer",
            "launch",
            "files",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    window = ""
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            found = subprocess.run(
                ["xdotool", "search", "--onlyvisible", "--name", "^Atlas could not open the app$"],
                env={**os.environ, **environment},
                capture_output=True,
                text=True,
                timeout=5,
            )
            if found.returncode == 0 and found.stdout.strip():
                window = found.stdout.splitlines()[0]
                break
            if process.poll() is not None:
                break
            time.sleep(0.2)
        assert window, "The refused dock launch showed no visible explanation."
        subprocess.run(
            ["xdotool", "windowactivate", "--sync", window],
            env={**os.environ, **environment},
            check=True,
            timeout=5,
        )
        subprocess.run(
            ["xdotool", "key", "--clearmodifiers", "Return"],
            env={**os.environ, **environment},
            check=True,
            timeout=5,
        )
        _, error = process.communicate(timeout=10)
        assert process.returncode != 0 and "Take over" in error, error
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate(timeout=5)


def press_dock(root: Path, app: str) -> str:
    """What the service answers the dock's button for `app` (as the dock's launcher asks)."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(60)
        connection.connect(str(root / "launch.sock"))
        connection.sendall(app.encode() + b"\n")
        return connection.makefile().readline().strip()


def wait_for_front_window(
    environment: dict[str, str], expected_classes: tuple[str, ...] = ("google-chrome", "chromium")
) -> str:
    """A dock receipt must name an app that actually becomes the active managed window."""
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        window = subprocess.check_output(
            ["xdotool", "getactivewindow"], env=environment, text=True, timeout=5
        ).strip()
        window_class = subprocess.check_output(
            ["xprop", "-id", window, "WM_CLASS"], env=environment, text=True, timeout=5
        )
        if any(f'"{name}"' in window_class.lower() for name in expected_classes):
            return window
        time.sleep(0.1)
    raise AssertionError(f"The dock did not bring {expected_classes} to the front.")
