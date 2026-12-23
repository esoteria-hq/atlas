"""Check what the Mac helper's full-screen input and app clicks may reach, without a screen.

Compiles the helper's own sources beside stand-ins for the window server, the event tap and an
accessibility tree (`mac-screen-input.swift`, `mac-app-clicks.swift`). Needs only `swiftc`: on Linux
`mac-linux-stubs.swift` takes the place of the macOS frameworks, so the logic can be checked there.

Usage: python3 mac_screen_input.py
"""

import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCES = HERE.parent / "mac" / "Sources" / "atlas-helper"
FRAMEWORKS = (
    "AppKit",
    "ApplicationServices",
    "Carbon",
    "CoreGraphics",
    "CryptoKit",
    "ImageIO",
    "UniformTypeIdentifiers",
)


def swiftc(folder: Path, *arguments: str) -> None:
    command = ["swiftc", "-swift-version", "5", "-suppress-warnings", *arguments]
    built = subprocess.run(command, cwd=folder, capture_output=True, text=True, check=False)
    if built.returncode:
        print(built.stderr)
        sys.exit(built.returncode)


def stand_ins(folder: Path) -> list[str]:
    """Modules named as macOS's frameworks, and the options that link them."""
    module = ("-emit-module", "-emit-library", "-module-name")
    stubs = HERE / "mac-linux-stubs.swift"
    swiftc(folder, *module, "MacStubs", str(stubs))
    links = ["-I.", "-L.", "-lMacStubs", "-Xlinker", f"-rpath={folder}"]
    for name in FRAMEWORKS:
        source = folder / f"{name}.swift"
        text = "@_exported import MacStubs\n"
        if name == "CryptoKit":
            text += (
                "public enum SHA256 {\n  public typealias Digest = Data\n"
                "  public static func hash(data: Data) -> Data { data }\n}\n"
            )
        source.write_text(text)
        swiftc(folder, *links, *module, name, str(source))
    return links + [f"-l{name}" for name in FRAMEWORKS]


def declared(source: str, *names: str) -> str:
    """These top-level declarations of a helper source, whose others need the whole helper."""
    text = (SOURCES / source).read_text()
    found = [re.search(rf"^(?:enum|struct) {name}\b.*?^}}", text, re.M | re.S) for name in names]
    return "\n".join(match.group(0) for match in found if match) + "\n"


def main() -> int:
    failed = 0
    with tempfile.TemporaryDirectory(prefix="atlas-screen-input-") as made:
        folder = Path(made)
        links = [] if sys.platform == "darwin" else stand_ins(folder)
        imports = "import AppKit\nimport ApplicationServices\n"
        pointer = folder / "Pointer.swift"
        pointer.write_text(
            imports + declared("AppPointer.swift", "MouseButton", "ScrollDirection")
        )
        fields = folder / "Fields.swift"
        fields.write_text(
            imports + declared("AppInput.swift", "Aim") + declared("AppCommands.swift", "Fields")
        )
        snapshots = folder / "Snapshots.swift"
        snapshots.write_text(imports + declared("AppState.swift", "AppSnapshots"))
        checks: dict[str, list[Path]] = {
            "mac-screen-input": [
                SOURCES / "ScreenCommands.swift",
                SOURCES / "ScreenObservation.swift",
                SOURCES / "Output.swift",
                pointer,
                fields,
            ],
            "mac-app-clicks": [
                SOURCES / "AppInput.swift",
                SOURCES / "ObservedElement.swift",
                snapshots,
                pointer,
            ],
        }
        for name, sources in checks.items():
            files = [*map(str, sources), str(HERE / f"{name}.swift")]
            swiftc(folder, *links, "-parse-as-library", "-o", name, *files)
            ran = subprocess.run(
                [str(folder / name)], capture_output=True, text=True, timeout=60, check=False
            )
            said = [line for line in ran.stdout.splitlines() if line.startswith("PASS")]
            print("\n".join(said) if ran.returncode == 0 else f"FAIL {name}\n{ran.stderr}")
            failed += ran.returncode != 0
    return int(failed > 0)


if __name__ == "__main__":
    sys.exit(main())
