"""Run the production AX parser and browser scan against explicit synthetic AX errors."""

import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCES = HERE.parent / "mac" / "Sources" / "atlas-helper"
with tempfile.TemporaryDirectory(prefix="atlas-browser-controls-") as folder:
    binary = str(Path(folder) / "browser-controls")
    build = subprocess.run(
        [
            "swiftc",
            str(SOURCES / "Accessibility.swift"),
            str(SOURCES / "Browsers.swift"),
            str(SOURCES / "BrowserControls.swift"),
            str(HERE / "mac-browser-controls.swift"),
            "-o",
            binary,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if build.returncode:
        print(build.stderr)
        sys.exit(build.returncode)
    result = subprocess.run([binary], capture_output=True, text=True, check=False)
    print(result.stdout.strip())
    if result.returncode:
        print(result.stderr.splitlines()[0] if result.stderr else "Browser controls check failed")
        sys.exit(1)
