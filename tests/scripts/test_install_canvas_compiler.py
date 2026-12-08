"""scripts/install.sh gives the Canvas compiler of the code it installs the TypeScript and React
types it checks a Canvas with: npm's packages at the versions and integrity desktop/bun.lock pins,
in the code's desktop/node_modules, where `node desktop/canvas/compile.mjs` finds them; on a test
computer of stand-ins (install_harness.py)."""

import base64
import hashlib
import io
import json
import tarfile
from pathlib import Path

from tests.scripts.install_harness import Computer, commit, computer

PINNED = {"typescript": "9.1.0", "@types/react": "29.2.0", "csstype": "8.3.0"}


def packed(name: str, version: str) -> bytes:
    """A made-up npm package: its package.json under `package/`, as npm packs one."""
    said = json.dumps({"name": name, "version": version}, indent=2).encode()
    held = io.BytesIO()
    with tarfile.open(fileobj=held, mode="w:gz") as tar:
        info = tarfile.TarInfo("package/package.json")
        info.size = len(said)
        tar.addfile(info, io.BytesIO(said))
    return held.getvalue()


def pinned_on(linux: Computer, registry: Path, served: dict[str, bytes]) -> None:
    """The source's desktop/bun.lock pins PINNED, as bun writes a package's line, and npm's registry
    serves each package's tarball, or what `served` gives in its place."""
    registry.mkdir()
    lines: list[str] = []
    for name, version in PINNED.items():
        tarball = packed(name, version)
        integrity = "sha512-" + base64.b64encode(hashlib.sha512(tarball).digest()).decode()
        lines.append(f'    "{name}": ["{name}@{version}", "", {{}}, "{integrity}"],')
        (registry / f"{name.split('/')[-1]}-{version}.tgz").write_bytes(served.get(name, tarball))
    (linux.source / "desktop").mkdir()
    (linux.source / "desktop" / "bun.lock").write_text(
        '{\n  "lockfileVersion": 1,\n  "packages": {\n' + "\n".join(lines) + "\n  },\n}\n"
    )
    commit(linux.source, "pins the Canvas compiler's packages")
    linux.env["NPM_PACKAGES"] = str(registry)


def installed_versions(linux: Computer) -> dict[str, str]:
    modules = linux.install_dir / "code" / "desktop" / "node_modules"
    return {
        name: json.loads((modules / name / "package.json").read_text())["version"]
        for name in PINNED
        if (modules / name / "package.json").is_file()
    }


def test_the_canvas_compiler_gets_the_typescript_and_react_types_bun_lock_pins(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    pinned_on(linux, tmp_path / "registry", {})

    installed = linux.install("--from", str(linux.source), "--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert installed_versions(linux) == PINNED
    assert "download https://registry.npmjs.org/@types/react/-/react-29.2.0.tgz" in linux.log()


def test_a_package_that_isn_t_the_one_bun_lock_pins_is_left_out_and_the_install_says_so(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    pinned_on(linux, tmp_path / "registry", {"typescript": packed("typescript", "6.6.6")})

    installed = linux.install("--from", str(linux.source), "--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == "done\thttp://127.0.0.1:8700"
    assert "typescript" not in installed_versions(linux)
    assert (
        "note\tAtlas couldn't download typescript, which it makes Canvases with, so it can't make"
        " one yet. Run this again to try once more."
    ) in installed.stdout.splitlines()
