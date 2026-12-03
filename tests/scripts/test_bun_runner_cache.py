"""The Bun kept on a runner is verified before it can run."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INSTALLER = ROOT / "scripts" / "install-bun.mjs"


def test_a_cached_bun_cannot_pass_by_reporting_the_pinned_revision(tmp_path: Path) -> None:
    cache = tmp_path / "tool cache"
    cache.mkdir()
    impostor = cache / "bun"
    (revision,) = re.findall(r'^const REVISION = "([^"]+)";$', INSTALLER.read_text(), re.M)
    impostor.write_text(f'#!/bin/sh\ntouch "$0.ran"\necho "{revision}"\n')
    impostor.chmod(0o755)
    npm = tmp_path / "npm.mjs"
    npm.write_text(
        'Object.defineProperty(process, "platform", { value: "linux" });\n'
        'Object.defineProperty(process, "arch", { value: "x64" });\n'
        "globalThis.fetch = async () => ({ ok: false, status: 503 });\n"
    )

    run = subprocess.run(
        [
            "node",
            "--import",
            str(npm),
            str(INSTALLER),
            str(cache),
            "--verify-cache",
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert "registry.npmjs.org/@oven/" in run.stderr and "503" in run.stderr
    assert run.returncode != 0
    assert not impostor.with_suffix(".ran").exists()
