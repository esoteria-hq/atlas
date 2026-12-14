"""Reuse the desktop built and smoke-tested by the PR base's successful merge candidate."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import stat
import subprocess
import sys
import tempfile
import time
import zipfile
from io import BytesIO
from pathlib import Path, PurePosixPath
from typing import Any

BUILD_INPUTS = (
    "desktop",
    "cloud_computer/coding_agent/package-lock.json",
    "cloud_computer/coding_agent/package.json",
    "cloud_computer/pi/package-lock.json",
    "cloud_computer/pi/package.json",
    ".gitignore",
    ".github/actions/desktop-packages",
    ".claude/skills/verify-atlas",
    "infra/verify-linux",
    "scripts/install-bun.mjs",
    "scripts/ci_smoke_build.py",
)
OUT = Path("desktop/out")
BUILT_FILES = {"main/index.js", "preload/index.js", "renderer/index.html", "canvas/runtime.js"}
DOWNLOAD_LIMIT = 16 * 1024 * 1024
EXTRACT_LIMIT = 32 * 1024 * 1024
RESTORE_SECONDS = 5


def _read(*command: str, timeout: float = RESTORE_SECONDS) -> bytes:
    return subprocess.check_output(command, stderr=subprocess.PIPE, timeout=timeout)


def artifact_key() -> str:
    """The tracked compile inputs and the installed build tools on this Linux runner."""
    before = ("NODE_OPTIONS", "NODE_PATH", "BUN_OPTIONS", "NODE_ENV", "BABEL_ENV")
    if any(name in os.environ for name in before) or any(
        name.startswith("VITE_") for name in os.environ
    ):
        raise ValueError("the desktop build has environment overrides")
    if any(Path("desktop").glob(".env*")) or any(Path.cwd().glob(".env*")):
        raise ValueError("the desktop build has an environment file")
    inputs = _read("git", "ls-tree", "HEAD", "--", *BUILD_INPUTS)
    build_env = {name: os.environ.get(name, "") for name in ("CI", "LANG", "LC_ALL", "TZ")}
    runner = platform.system(), platform.machine(), platform.libc_ver()
    runtime = json.dumps([runner, build_env]).encode()
    excludes = Path(_read("git", "rev-parse", "--git-path", "info/exclude").decode().strip())
    versions = (
        excludes.read_bytes() if excludes.is_file() else b"",
        Path("/etc/os-release").read_bytes(),
        _read("node", "--version"),
        _read("bun", "--revision"),
    )
    fingerprint = hashlib.sha256(b"\0".join((inputs, runtime, *versions)))
    return f"smoke-desktop-v1-{fingerprint.hexdigest()}"


def _unpack(data: bytes, digest: str, output: Path) -> None:
    if digest != f"sha256:{hashlib.sha256(data).hexdigest()}":
        raise ValueError("the desktop artifact digest did not match")
    with zipfile.ZipFile(BytesIO(data)) as archive:
        files: set[str] = set()
        names: set[str] = set()
        total = 0
        for entry in archive.infolist():
            path = PurePosixPath(entry.filename)
            kind = stat.S_IFMT(entry.external_attr >> 16)
            if (
                not path.parts
                or path.is_absolute()
                or ".." in path.parts
                or "\\" in entry.filename
                or path.as_posix() in names
                or kind not in {0, stat.S_IFREG, stat.S_IFDIR}
            ):
                raise ValueError("the desktop artifact has an invalid path")
            names.add(path.as_posix())
            if not entry.is_dir():
                files.add(path.as_posix())
                total += entry.file_size
        if not files >= BUILT_FILES or total > EXTRACT_LIMIT or len(names) > 1024:
            raise ValueError("the desktop artifact does not contain the expected build")
        with tempfile.TemporaryDirectory(prefix="ci-smoke-build-", dir=output.parent) as temp:
            built = Path(temp, "out")
            archive.extractall(built)
            built.rename(output)


def _rest_artifact(repository: str, base: str, key: str, deadline: float) -> dict[str, Any]:
    def api(path: str) -> Any:
        return json.loads(
            _read("gh", "api", f"repos/{repository}/{path}", timeout=deadline - time.monotonic())
        )

    runs = api(
        f"actions/workflows/ci.yml/runs?event=merge_group&status=success&head_sha={base}&per_page=1"
    )["workflow_runs"]
    if len(runs) != 1:
        raise ValueError("there is no successful CI run for the main base")
    run = runs[0]
    if (
        run["head_sha"] != base
        or run["head_repository"]["full_name"] != repository
        or not run["head_branch"].startswith("gh-readonly-queue/main/pr-")
        or run["event"] != "merge_group"
        or run["status"] != "completed"
        or run["conclusion"] != "success"
    ):
        raise ValueError("CI did not verify the main base")
    name = f"{key}-attempt-{run['run_attempt']}"
    artifacts = api(f"actions/runs/{run['id']}/artifacts?name={name}")["artifacts"]
    if len(artifacts) != 1:
        raise ValueError("the main base has no desktop build for these inputs")
    artifact = artifacts[0]
    if (
        artifact["name"] != name
        or artifact["expired"]
        or not 0 < artifact["size_in_bytes"] <= DOWNLOAD_LIMIT
        or artifact["workflow_run"]["id"] != run["id"]
        or artifact["workflow_run"]["head_sha"] != base
    ):
        raise ValueError("the desktop artifact did not match the main run")
    return artifact


def restore() -> str:
    """Only turn off compilation after restoring this checkout's verified desktop."""
    current, parent = _read("git", "rev-parse", "HEAD", "HEAD^1").decode().splitlines()
    if (
        os.environ["GITHUB_EVENT_NAME"] != "pull_request"
        or os.environ["GITHUB_BASE_REF"] != "main"
        or current != os.environ["GITHUB_SHA"]
        or parent != os.environ["PR_BASE_SHA"]
        or OUT.exists()
    ):
        raise ValueError("the checkout is not a clean PR merge against its main base")
    key = artifact_key()
    repository = os.environ["GITHUB_REPOSITORY"]
    deadline = time.monotonic() + RESTORE_SECONDS
    artifact = _rest_artifact(repository, parent, key, deadline)
    data = _read(
        "gh",
        "api",
        f"repos/{repository}/actions/artifacts/{artifact['id']}/zip",
        timeout=deadline - time.monotonic(),
    )
    if len(data) != artifact["size_in_bytes"]:
        raise ValueError("the desktop artifact size did not match")
    _unpack(data, artifact["digest"], OUT)
    return str(artifact["workflow_run"]["id"])


def main(command: str) -> None:
    output = Path(os.environ["GITHUB_OUTPUT"])
    try:
        if command == "key":
            key = artifact_key()
            with output.open("a") as stream:
                print(f"key={key}", file=stream)
            return
        run = restore()
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        subprocess.SubprocessError,
        zipfile.BadZipFile,
    ) as error:
        print(f"CI desktop build will not be reused: {error}")
        return
    with output.open("a") as stream:
        print("restored=true", file=stream)
    print(f"CI restored the desktop from successful main run {run}")


if __name__ == "__main__":
    main(sys.argv[1])
