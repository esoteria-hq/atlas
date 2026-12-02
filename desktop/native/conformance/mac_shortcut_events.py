"""Compile and exercise the real Mac shortcut classes without installing a global event tap."""

import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCES = HERE.parent / "mac" / "Sources" / "atlas-helper"
with tempfile.TemporaryDirectory(prefix="atlas-shortcuts-") as folder:
    binary = str(Path(folder) / "events")
    subprocess.run(
        [
            "swiftc",
            str(SOURCES / "Chord.swift"),
            str(SOURCES / "ChordKey.swift"),
            str(SOURCES / "Clock.swift"),
            str(SOURCES / "Output.swift"),
            str(HERE / "mac-shortcut-events.swift"),
            "-o",
            binary,
        ],
        check=True,
    )
    subprocess.run([binary], check=True)
