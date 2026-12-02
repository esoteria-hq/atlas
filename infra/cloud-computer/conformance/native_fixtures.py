"""Accessibility fixture diagnostics expose metadata without private entry values."""

import hashlib
import subprocess
from collections.abc import Callable
from pathlib import Path


def fixture_metadata(
    identity: str, app: str, as_user: Callable[..., subprocess.CompletedProcess[str]]
) -> dict[str, object]:
    """Diagnose fixture accessibility without returning entry values or screenshot pixels."""
    root = Path("/data") / "tasks" / hashlib.sha256(identity.encode()).hexdigest() / "display"
    bus = "unix:path=" + str(root / "bus.sock")
    script = (
        "import pyatspi, runpy; desktop=pyatspi.Registry.getDesktop(0); "
        "print('apps', [(app.name, app.childCount) for app in desktop]); "
        "audit=runpy.run_path('/opt/cloud-computer/current/cloud_computer/native_credentials.py'); "
        f"print('safe', audit['safe']({app!r}))"
    )
    result = as_user(
        "cc-browser",
        "env",
        "DBUS_SESSION_BUS_ADDRESS=" + bus,
        "AT_SPI_BUS_ADDRESS=" + bus,
        "/usr/bin/python3",
        "-c",
        script,
        timeout=10,
    )
    return {"returncode": result.returncode, "metadata": result.stdout, "error": result.stderr}
