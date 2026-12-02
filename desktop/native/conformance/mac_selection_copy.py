"""Exercise real Mac selection copying on an isolated pasteboard without keyboard input."""

import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCES = HERE.parent / "mac" / "Sources" / "atlas-helper"
with tempfile.TemporaryDirectory(prefix="atlas-selection-copy-") as folder:
    binary = str(Path(folder) / "selection-copy")
    build = subprocess.run(
        [
            "swiftc",
            str(SOURCES / "Selection.swift"),
            str(HERE / "mac-selection-copy.swift"),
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
        print(result.stderr.strip() if result.stderr else "Selection copy check failed")
        sys.exit(1)
