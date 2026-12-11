"""Credential-free Git snapshot import/export inside the task's unprivileged sandbox."""

import base64
import hashlib
import json
import os
import posixpath
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, cast

LIMIT = 35_000_000
SHA = re.compile(r"^[a-f0-9]{40}$")


def git(root: Path, *arguments: str) -> bytes:
    environment = {
        "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
        "HOME": str(root),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0",
        "LANG": "C.UTF-8",
    }
    return subprocess.run(
        [
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "core.fsmonitor=false",
            "-c",
            "core.attributesFile=/dev/null",
            "-c",
            "protocol.allow=never",
            "-c",
            "user.name=Atlas",
            "-c",
            "user.email=atlas@localhost",
            "-C",
            str(root),
            *arguments,
        ],
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=90,
        check=True,
    ).stdout


def safe_path(name: str) -> str:
    parts = name.split("/")
    if not name or name.startswith("/") or any(p in {"", ".", "..", ".git"} for p in parts):
        raise ValueError("Repository paths must stay inside the checkout, outside Git metadata.")
    if "\\0" in name or len(name.encode()) > 4096:
        raise ValueError("Repository path is unsafe.")
    return name


def import_tree(request: dict[str, Any], root: Path) -> dict[str, str]:
    if root.exists():
        if root.is_symlink() or (root / ".git").is_symlink():
            raise ValueError("This checkout no longer has a verifiable Git directory.")
        return {"tree": git(root, "rev-parse", "HEAD^{tree}").decode().strip()}
    parent = root.parent
    parent.mkdir(parents=True, exist_ok=True)
    if any(p.is_symlink() for p in [parent, *parent.parents]):
        raise ValueError("Repository folders cannot follow symbolic links.")
    entries = cast(list[dict[str, str]], request["entries"])
    if len(entries) > 10000:
        raise ValueError("This repository exceeds the initial entry bound.")
    with tempfile.TemporaryDirectory(prefix=".checkout-", dir=parent) as temporary:
        staging = Path(temporary)
        total = 0
        links: list[tuple[Path, str]] = []
        submodules: list[dict[str, str]] = []
        for entry in entries:
            name = safe_path(entry["path"])
            destination = staging / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            mode = entry["mode"]
            if mode == "160000":
                if not SHA.fullmatch(entry["sha"]):
                    raise ValueError("Invalid submodule object.")
                submodules.append(entry)
                continue
            content = base64.b64decode(entry["content"], validate=True)
            total += len(content)
            if total > LIMIT or mode not in {"100644", "100755", "120000"}:
                raise ValueError("Repository contents exceed the supported transfer bound.")
            if mode == "120000":
                target = content.decode()
                normalized = posixpath.normpath(posixpath.join(posixpath.dirname(name), target))
                if target.startswith("/") or normalized == ".." or normalized.startswith("../"):
                    raise ValueError("Repository links cannot leave the checkout.")
                links.append((destination, target))
            else:
                with destination.open("xb") as stream:
                    stream.write(content)
                destination.chmod(0o775 if mode == "100755" else 0o664)
        for destination, target in links:
            destination.symlink_to(target)
        git(staging, "init", "-q")
        git(staging, "add", "--all")
        for entry in submodules:
            git(
                staging,
                "update-index",
                "--add",
                "--cacheinfo",
                "160000",
                entry["sha"],
                entry["path"],
            )
        git(staging, "commit", "--allow-empty", "-qm", "Atlas private checkout")
        tree = git(staging, "rev-parse", "HEAD^{tree}").decode().strip()
        expected = request.get("tree")
        if expected and expected != tree:
            raise ValueError("The checkout tree does not match GitHub's snapshot.")
        staging.rename(root)
    return {"tree": tree}


def export_tree(request: dict[str, Any], root: Path) -> dict[str, str]:
    if root.is_symlink() or (root / ".git").is_symlink():
        raise ValueError("This checkout's Git directory is unverifiable.")
    head = git(root, "rev-parse", "--verify", "HEAD").decode().strip()
    if not SHA.fullmatch(head):
        raise ValueError("Choose a committed Git HEAD.")
    tree = git(root, "rev-parse", head + "^{tree}").decode().strip()
    listed = git(root, "ls-tree", "-rz", "--full-tree", head)
    if len(listed) > 2_000_000:
        raise ValueError("The repository tree exceeds the supported bound.")
    entries: list[dict[str, str]] = []
    total = 0
    for raw in listed.split(b"\0"):
        if not raw:
            continue
        metadata, encoded_path = raw.split(b"\t", 1)
        mode, kind, sha = metadata.decode().split()
        name = safe_path(encoded_path.decode())
        entry = {"path": name, "mode": mode, "sha": sha, "content": ""}
        if kind == "blob":
            size = int(git(root, "cat-file", "-s", sha))
            total += size
            if total > LIMIT:
                raise ValueError("Committed files exceed the initial 35 MB transfer bound.")
            content = git(root, "cat-file", "blob", sha)
            if len(content) != size:
                raise ValueError("Git changed while exporting its committed files.")
            entry["content"] = base64.b64encode(content).decode()
        elif kind != "commit" or mode != "160000":
            raise ValueError("Unsupported Git object.")
        entries.append(entry)
        if len(entries) > 10000:
            raise ValueError("The checkout exceeds the entry bound.")
    output = Path(request["output"])
    encoded = json.dumps({"head": head, "tree": tree, "entries": entries}).encode()
    temporary = output.with_name(output.name + "-" + os.urandom(8).hex() + ".next")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o660)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(encoded)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(output)
    return {
        "tree": tree,
        "path": "downloads/" + output.name,
        "digest": hashlib.sha256(encoded).hexdigest(),
    }


def main() -> None:
    request = cast(dict[str, Any], json.loads(Path(sys.argv[1]).read_text()))
    root = Path(request["root"])
    answer = (
        import_tree(request, root)
        if request["action"] == "checkout"
        else export_tree(request, root)
    )
    print(json.dumps(answer))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(json.dumps({"error": str(error)}))
        sys.exit(1)
