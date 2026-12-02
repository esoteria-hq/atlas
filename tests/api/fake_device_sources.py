"""Selected Device sources answer existing native reads over the authenticated Device line."""

import base64
import posixpath
from typing import Any

from tests.api.fake_mac_files import MacFolders


class DeviceSources(MacFolders):
    def __init__(self) -> None:
        super().__init__()
        self.note: dict[str, Any] = {
            "id": "note://deal",
            "title": "Buyer next step",
            "folder": "Deals",
            "account": "iCloud",
            "modified": "2026-10-14T10:00:00Z",
            "shared": False,
            "text": "Draft terms being reviewed.",
        }
        self.messages: list[dict[str, Any]] = []
        self.vault_text = "Draft terms being reviewed."
        self.vault_id = "vault-one"
        self.refused: str | None = None
        self.links: dict[str, str] = {}
        # Folders files.read and files.list name where they really are, as Desktop or Documents
        # kept in iCloud Drive: `~/Desktop` -> `~/Library/Mobile Documents/.../Desktop`.
        self.read_places: dict[str, str] = {}

    def shown(self, path: str) -> str:
        """`path` as this Mac names it: links followed, `.` settled, a folder still ending `/`."""
        named = "~/" + posixpath.normpath(path[2:])
        for link, target in self.links.items():
            if named == link or named.startswith(link + "/"):
                named = target + named[len(link) :]
        return named + "/" if path.endswith("/") else named

    def read_form(self, path: str) -> str:
        """`path` (as the change feed names it) as files.read and files.list name it."""
        for place, really in self.read_places.items():
            if path == place or path.startswith(place + "/"):
                return really + path[len(place) :]
        return path

    def answer(self, ask: dict[str, Any]) -> dict[str, Any]:
        method, params = ask["method"], ask["params"]
        if method in {"files.changed", "files.present", "files.fetch"}:
            return super().answer(ask)
        self.asked.append((method, params))
        if self.refused:
            return {
                "type": "refusal",
                "id": ask["id"],
                "code": self.refused,
                "message": "The selected source is unavailable on this Device.",
            }
        if method == "files.scope":
            path = self.shown(params["path"])
            eligible = (
                self._in_reach(path.rstrip("/") + "/atlas-scope.txt")
                if params["folder"]
                else self._in_reach(path)
            )
            result = {
                "path": path,
                "read_path": self.read_form(path),
                "eligible": eligible,
                "present": params["folder"] or path in self.files,
                "reason": None
                if eligible
                else "This path is outside the enabled background file scope.",
            }
        elif method == "notes.read":
            result = {"note": self.note}
        elif method == "notes.append":
            self.note["text"] += "\n" + params["text"]
            self.note["modified"] = "2026-10-15T00:20:00Z"
            result = {
                "note": {k: self.note[k] for k in ("id", "title", "folder", "account", "shared")},
                "appended": True,
            }
        elif method == "imessage.read":
            result = {
                "conversation": {
                    "chat_id": params["chat_id"],
                    "name": "Buyer",
                    "group": False,
                    "people": ["buyer@acme.com"],
                },
                "messages": self.messages,
                "more": False,
                "next_cursor": None,
            }
        elif method == "obsidian.read":
            import hashlib

            result = {
                "vault_id": self.vault_id,
                "vault": "Deals",
                "path": params["path"],
                "text": self.vault_text,
                "fingerprint": hashlib.sha256(self.vault_text.encode()).hexdigest(),
            }
        elif method == "files.list":
            root = params["path"].rstrip("/")
            paths = [
                path for path in self.files if path.startswith(root + "/") and self._in_reach(path)
            ]
            result = {
                "path": self.read_form(root),
                "entries": [
                    {
                        "name": path.rsplit("/", 1)[1],
                        "folder": False,
                        "size": len(self.files[path].data),
                        "changed": self.files[path].changed,
                    }
                    for path in paths[: params["limit"]]
                ],
                "more": max(0, len(paths) - params["limit"]),
            }
        elif method == "files.read":
            path = params["path"]
            if path not in self.files:
                return {
                    "type": "refusal",
                    "id": ask["id"],
                    "code": "not_found",
                    "message": "The selected file is absent.",
                }
            file = self.files[path]
            data = file.data[params["offset"] : params["offset"] + 1024 * 1024]
            result = {
                "path": self.read_form(path),
                "data": base64.b64encode(data).decode(),
                "size": len(file.data),
                "end": params["offset"] + len(data) == len(file.data),
                "fingerprint": self.fingerprint(path),
                "changed": file.changed,
            }
        else:
            return {
                "type": "refusal",
                "id": ask["id"],
                "code": "bad_request",
                "message": "This source fixture does not implement " + method,
            }
        return {"type": "answer", "id": ask["id"], "result": result}
