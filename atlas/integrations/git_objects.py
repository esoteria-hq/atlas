"""Validate transferred Git blobs and trees without executing repository code on the Server."""

import base64
import hashlib
from typing import Any, cast


def object_sha(kind: str, content: bytes) -> str:
    return hashlib.sha1(
        kind.encode() + b" " + str(len(content)).encode() + b"\0" + content,
        usedforsecurity=False,
    ).hexdigest()


def tree_sha(entries: list[dict[str, Any]]) -> str:
    root: dict[str, Any] = {}
    total = 0
    for entry in entries:
        name, mode, sha = str(entry["path"]), str(entry["mode"]), str(entry["sha"])
        parts = name.split("/")
        if (
            not name
            or name.startswith("/")
            or any(p in {"", ".", "..", ".git"} for p in parts)
            or "\0" in name
        ):
            raise ValueError("The repository contains an unsafe path.")
        if len(sha) != 40 or any(c not in "0123456789abcdef" for c in sha):
            raise ValueError("The repository contains an invalid Git object.")
        if mode not in {"100644", "100755", "120000", "160000"}:
            raise ValueError("The repository contains an unsupported mode.")
        if mode != "160000":
            content = base64.b64decode(str(entry["content"]), validate=True)
            total += len(content)
            if total > 35_000_000 or object_sha("blob", content) != sha:
                raise ValueError("The repository blob digest or byte bound does not match.")
        folder = root
        for component in parts[:-1]:
            item = folder.setdefault(component, {})
            if not isinstance(item, dict):
                raise ValueError("The repository has overlapping paths.")
            folder = cast(dict[str, Any], item)
        if parts[-1] in folder:
            raise ValueError("The repository has duplicate paths.")
        folder[parts[-1]] = (mode, sha)
    if len(entries) > 10000:
        raise ValueError("The repository exceeds its entry bound.")
    return _tree(root)


def _tree(folder: dict[str, Any]) -> str:
    content = bytearray()
    for name in sorted(
        folder, key=lambda n: (n + "/" if isinstance(folder[n], dict) else n).encode()
    ):
        item = folder[name]
        mode, sha = ("40000", _tree(cast(dict[str, Any], item))) if isinstance(item, dict) else item
        content.extend(str(mode).encode() + b" " + name.encode() + b"\0" + bytes.fromhex(sha))
    return object_sha("tree", bytes(content))
