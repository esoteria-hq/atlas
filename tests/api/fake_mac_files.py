"""The rep's folders on the pretend Mac, as Files (mac_files) serves them over the device line:
files.changed, files.present and files.fetch answered from files a test puts there, with Filter 1
applied as the real Mac applies it (desktop/src/main/mac-files/), and files.read and files.list,
which read any file or list any folder there by its `~/` path or its path under the Mac's real
home folder (`home`), answering with its `~/` path as the real Mac does.

    folders = MacFolders()
    folders.add("~/Documents/Acme_orgchart.pdf", pdf_bytes, changed=T, pages=3)
    folders.add("~/Library/Mobile Documents/com~apple~CloudDocs/deck.pptx", b"…", changed=T,
                downloaded=False)                    # in iCloud only: never listed or sent
    folders.change("~/Documents/Acme_orgchart.pdf", new_bytes, changed=T + 60)
    folders.add("~/Downloads/MSA.pdf", msa, changed=T - 86_400, arrived=T)  # copied in at T
    folders.move("~/Documents/Acme_orgchart.pdf", "~/Desktop/Org chart.pdf")
    folders.delete("~/Desktop/Org chart.pdf")
    folders.switch_off("downloads")                  # and switch_on

    with mac_on_the_line(client, "mac_files") as mac, mac.serving(folders):
        ...                                          # every ask is answered from the folders

A folder holds `.git` when a file under it is in its `.git` folder
(`folders.add("~/Documents/atlas/.git/HEAD", b"ref", changed=T)`). `MacFolders(page_size=2)`
makes files.changed's pages small. `folders.asked` records each ask's method and params in order;
`folders.fingerprint(path)` is a file's fingerprint now. files.changed lists only files within
the ask's `most_bytes` and `most_pages`, changed in its window or arrived at `since` or later
(ordered by when their contents changed either way). files.fetch refuses as the Mac does:
`not_found`, `switched_off`, `not_downloaded`, `bad_request` (not a file Filter 1 lets through,
or past its end) and `changed` (the fingerprint no longer matches).
"""

import base64
import hashlib
import json
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

type Json = dict[str, Any]

# Each folder Files reads, by its name on the line, from the rep's home folder.
FOLDERS = {
    "desktop": "~/Desktop",
    "documents": "~/Documents",
    "downloads": "~/Downloads",
    "icloud_drive": "~/Library/Mobile Documents/com~apple~CloudDocs",
}
KINDS = {".pdf", ".docx", ".pptx", ".xlsx", ".xls", ".csv", ".txt", ".md"}
# A folder by one of these names is skipped whole, as is a folder holding .git.
CODE_FOLDERS = {"node_modules", ".venv", "venv", "__pycache__", "dist", "build", "target"}
CHUNK = 1024 * 1024


@dataclass
class FileOnTheMac:
    data: bytes
    # Unix seconds.
    changed: float
    pages: int | None
    # False: macOS keeps it only in iCloud, and reading it would download it.
    downloaded: bool
    # When it arrived in its folder (Spotlight's kMDItemDateAdded), Unix seconds.
    arrived: float


class Refusal(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class MacFolders:
    """The pretend Mac's folders. `page_size` is how many files a files.changed page holds;
    `home` is the Mac's real home folder, which `~` stands for."""

    def __init__(self, page_size: int = 50, home: str = "/Users/maya") -> None:
        self.page_size = page_size
        self.home = home
        self.files: dict[str, FileOnTheMac] = {}
        self.folders_off: set[str] = set()
        self.asked: list[tuple[str, Json]] = []

    def add(
        self,
        path: str,
        data: bytes,
        *,
        changed: float,
        pages: int | None = None,
        downloaded: bool = True,
        arrived: float | None = None,
    ) -> None:
        """`arrived`: when it was copied, moved or unzipped there; else when it was made."""
        arrived = changed if arrived is None else arrived
        self.files[path] = FileOnTheMac(data, changed, pages, downloaded, arrived)

    def change(self, path: str, data: bytes, *, changed: float) -> None:
        self.files[path].data = data
        self.files[path].changed = changed

    def move(self, path: str, to: str) -> None:
        """Moved or renamed: the same contents and time at a new path."""
        self.files[to] = self.files.pop(path)

    def delete(self, path: str) -> None:
        del self.files[path]

    def switch_off(self, folder: str) -> None:
        self.folders_off.add(folder)

    def switch_on(self, folder: str) -> None:
        self.folders_off.discard(folder)

    def fingerprint(self, path: str) -> str:
        return hashlib.sha256(self.files[path].data).hexdigest()

    def answer(self, ask: Json) -> Json:
        """The frame the Mac sends back for an ask: its answer, or its refusal."""
        method: str = ask["method"]
        params: Json = ask["params"]
        self.asked.append((method, params))
        try:
            answers = {
                "files.changed": self._changed,
                "files.present": self._present,
                "files.fetch": self._fetch,
                "files.read": self._read,
                "files.list": self._list,
            }
            if method not in answers:
                raise Refusal("bad_request", f"This computer can't do {method}.")
            result = answers[method](params)
        except Refusal as refused:
            return {
                "type": "refusal",
                "id": ask["id"],
                "code": refused.code,
                "message": refused.message,
            }
        except Exception as error:  # noqa: BLE001 - the fake's own slip fails the ask, not the line
            return {"type": "refusal", "id": ask["id"], "code": "failed", "message": repr(error)}
        return {"type": "answer", "id": ask["id"], "result": result}

    def _changed(self, params: Json) -> Json:
        since: float | None = params["since"]
        before: float | None = params["before"]
        after = json.loads(params["cursor"]) if params["cursor"] else None
        limits = (params["most_bytes"], params["most_pages"])
        listed = sorted(
            (
                (file.changed, path)
                for path, file in self.files.items()
                if self._listed(path)
                and _within(file, *limits)
                and (since is None or file.changed >= since or file.arrived >= since)
                and (before is None or file.changed < before)
            ),
            key=lambda entry: (-entry[0], entry[1]),
        )
        if after is not None:
            listed = [e for e in listed if (-e[0], e[1]) > (-after[0], after[1])]
        page = listed[: self.page_size]
        more = len(listed) > len(page)
        return {
            "files": [self._entry(path) for _, path in page],
            "cursor": json.dumps(list(page[-1])) if more else None,
        }

    def _present(self, params: Json) -> Json:
        return {"files": [self._presence(file) for file in params["files"]]}

    def _presence(self, listed: Json) -> Json:
        path: str = listed["path"]
        if path in self.files and self._in_reach(path):
            return {"path": path, "place": "here", "moved_to": None}
        name = PurePosixPath(path).name
        alike = sorted(
            (
                other
                for other, file in self.files.items()
                if len(file.data) == listed["size"] and self._listed(other)
            ),
            key=lambda other: PurePosixPath(other).name != name,
        )
        moved_to = next((o for o in alike if self.fingerprint(o) == listed["fingerprint"]), None)
        place = "gone" if moved_to is None else "moved"
        return {"path": path, "place": place, "moved_to": moved_to}

    def _fetch(self, params: Json) -> Json:
        path: str = params["path"]
        offset: int = params["offset"]
        file = self.files.get(path)
        if file is None:
            raise Refusal("not_found", "That file isn't on this Mac any more.")
        if _folder(path) in self.folders_off:
            raise Refusal("switched_off", "That file's folder is switched off for Atlas.")
        if not file.downloaded:
            raise Refusal("not_downloaded", "That file is in iCloud, not downloaded to this Mac.")
        if not self._listed(path):
            raise Refusal("bad_request", "That isn't a file Atlas reads.")
        if self.fingerprint(path) != params["fingerprint"]:
            raise Refusal("changed", "That file changed since Atlas listed it.")
        if offset > len(file.data):
            raise Refusal("bad_request", "That's past the end of the file.")
        chunk = file.data[offset : offset + CHUNK]
        return {
            "data": base64.b64encode(chunk).decode(),
            "size": len(file.data),
            "end": offset + len(chunk) >= len(file.data),
        }

    def _shown(self, asked: str) -> str:
        """`asked` as the Mac spells it: from `~` under its home folder."""
        return "~" + asked.removeprefix(self.home) if asked.startswith(f"{self.home}/") else asked

    def _list(self, params: Json) -> Json:
        asked: str = params["path"]
        folder = self._shown(asked).rstrip("/")
        under = [path for path in self.files if path.startswith(f"{folder}/")]
        if not under:
            raise Refusal("not_found", f"{asked} isn't on this Mac.")
        names = sorted({path.removeprefix(f"{folder}/").split("/", 1)[0] for path in under})
        entries = [
            {
                "name": name,
                "folder": f"{folder}/{name}" not in self.files,
                "size": len(file.data) if (file := self.files.get(f"{folder}/{name}")) else 0,
                "changed": file.changed if file else 0.0,
            }
            for name in names
        ]
        limit: int = params["limit"]
        return {"path": folder, "entries": entries[:limit], "more": max(0, len(entries) - limit)}

    def _read(self, params: Json) -> Json:
        asked: str = params["path"]
        offset: int = params["offset"]
        path = self._shown(asked)
        file = self.files.get(path)
        if file is None:
            raise Refusal("not_found", f"{asked} isn't on this Mac.")
        if params["fingerprint"] not in (None, self.fingerprint(path)):
            raise Refusal("changed", f"{path} changed while Atlas read it.")
        chunk = file.data[offset : offset + CHUNK]
        return {
            "path": path,
            "data": base64.b64encode(chunk).decode(),
            "size": len(file.data),
            "end": offset + len(chunk) >= len(file.data),
            "fingerprint": self.fingerprint(path),
            "changed": file.changed,
        }

    def _entry(self, path: str) -> Json:
        file = self.files[path]
        return {
            "path": path,
            "size": len(file.data),
            "changed": file.changed,
            "pages": file.pages,
            "fingerprint": self.fingerprint(path),
        }

    def _listed(self, path: str) -> bool:
        """Whether Filter 1 lets the file through."""
        file = self.files[path]
        name = PurePosixPath(path).name
        return (
            self._in_reach(path)
            and PurePosixPath(path).suffix.lower() in KINDS
            # Office's own lock files, which it hides.
            and not name.startswith("~$")
            and file.downloaded
        )

    def _in_reach(self, path: str) -> bool:
        """In a folder switched on, and neither hidden nor in a hidden, app or code folder."""
        folder = _folder(path)
        if folder is None or folder in self.folders_off:
            return False
        file = PurePosixPath(path)
        above_root = PurePosixPath(FOLDERS[folder]).parent
        parents = file.parents[: file.parents.index(above_root)]
        return not file.name.startswith(".") and not any(map(self._skipped, parents))

    def _skipped(self, folder: PurePosixPath) -> bool:
        holds_git = any(path.startswith(f"{folder}/.git/") for path in self.files)
        return (
            folder.name.startswith(".")
            or folder.name.lower().endswith(".app")
            or folder.name in CODE_FOLDERS
            or holds_git
        )


def _within(file: FileOnTheMac, most_bytes: int, most_pages: int) -> bool:
    """Within the size, and the pages when Spotlight counts them, that the engine reads."""
    return len(file.data) <= most_bytes and (file.pages is None or file.pages <= most_pages)


def _folder(path: str) -> str | None:
    """Which of the folders the path is in, switched on or not."""
    return next((f for f, root in FOLDERS.items() if path.startswith(root + "/")), None)
