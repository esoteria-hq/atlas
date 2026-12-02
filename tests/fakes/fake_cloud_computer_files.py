"""The file routes of the fake cloud computer (`tests.fakes.fake_cloud_computer`): its files,
the file tools' requests, the trash, the move list, a repository's files and the files a
command's `rm -rf --` removes."""

import base64
import fnmatch
import hashlib
import json
import re
import shlex
from typing import Any

import httpx

from atlas.integrations.git_objects import object_sha, tree_sha

type Json = dict[str, Any]


class FakeFiles:
    """What `FakeCloudComputer` keeps of files, as its docstring describes them."""

    def __init__(self) -> None:
        super().__init__()
        self._files: dict[str, bytes] = {}
        # Uploads begun, by path, until their last chunk.
        self._uploading: dict[str, bytes] = {}
        # The skill packages moving in finds in the moved Project folders (`/home/move-in`).
        self.moved_skills: list[Json] = []
        # Where moving in moves a Project whose name was taken, by its id (else to its name).
        self.moved_folders: dict[str, str] = {}
        # Whether each task the move list names had old folders, so the answer says each moved.
        self.old_task_folders = False
        # What `/files/delete` moved to the trash, by the path it had.
        self.trashed: list[str] = []

    def file(self, path: str, content: bytes) -> None:
        """A file in the cloud computer's downloads or work folder."""
        self._files[path] = content

    def content(self, path: str) -> bytes | None:
        """What the file at `path` holds now; None when there is none."""
        return self._files.get(path)

    def remove_file(self, path: str) -> None:
        del self._files[path]

    def _removed_by(self, command: str) -> None:
        """Remove the files at or under each path the command's `rm -rf -- <path>` names."""
        for named in re.findall(r"rm -rf -- ('[^']*'|[^\s;]+)", command):
            [target] = shlex.split(named)
            for name in [n for n in self._files if n == target or n.startswith(f"{target}/")]:
                del self._files[name]

    def _file_route(self, path: str, body: Json) -> httpx.Response | None:
        """The answer to a file request or the move list; None for any other path."""
        match path:
            case "/home/move-in":
                moved = {p["id"]: p["name"] for p in body["projects"]} | self.moved_folders
                tasks = [t["task_id"] for t in body["tasks"]] if self.old_task_folders else []
                return answer(200, {"skills": self.moved_skills, "projects": moved, "tasks": tasks})
            case "/files/info" | "/files/read":
                content = self._files.get(body["path"])
                if content is None:
                    error = (
                        f"There is no file at {body['path']} in the cloud computer's downloads or "
                        "work folders."
                    )
                    return answer(404, {"error": error})
                if path == "/files/read":
                    return httpx.Response(200, content=content)
                return answer(
                    200,
                    {
                        "name": body["path"].rsplit("/", 1)[-1],
                        "size": len(content),
                        "digest": hashlib.sha256(content).hexdigest(),
                    },
                )
            case (
                "/files/lines" | "/files/write" | "/files/patch" | "/files/search" | "/files/upload"
            ):
                return self._file_tool(path, body)
            case "/files/delete":
                if self._files.pop(body["path"], None) is None:
                    return answer(404, {"error": f"{body['path']} isn't in the home folder."})
                self.trashed.append(body["path"])
                return answer(200, {"path": body["path"]})
            case "/repositories/work":
                return self._repository(body)
            case _:
                return None

    def _uploaded(self, name: str, body: Json) -> httpx.Response:
        """A chunk of a new file, as the service keeps it: never over a file already there."""
        if name in self._files:
            return answer(409, {"error": f"{name} is already there: upload it under another name."})
        staged = self._uploading.get(name, b"") if body["offset"] else b""
        if len(staged) != body["offset"]:
            return answer(409, {"error": f"A piece of {name} went missing: upload it again."})
        staged += base64.b64decode(body["content_base64"])
        if body["end"]:
            self._files[name] = staged
            self._uploading.pop(name, None)
        else:
            self._uploading[name] = staged
        return answer(200, {"path": name, "bytes": len(staged), "done": body["end"]})

    def _file_tool(self, path: str, body: Json) -> httpx.Response:
        name: str = body["path"]
        if path == "/files/write":
            created = name not in self._files
            if body.get("expected_digest") and (
                created or hashlib.sha256(self._files[name]).hexdigest() != body["expected_digest"]
            ):
                return answer(409, {"error": "The source version changed."})
            self._files[name] = body["content"].encode()
            size = len(self._files[name])
            return answer(200, {"path": name, "bytes": size, "created": created})
        if path == "/files/search":
            return answer(200, self._searched(body))
        if path == "/files/upload":
            return self._uploaded(name, body)
        if name not in self._files:
            return answer(404, {"error": f"There is no file at {name} on the cloud computer."})
        text = self._files[name].decode()
        if path == "/files/lines":
            lines = text.removesuffix("\n").split("\n")
            first, limit = body["offset"], body["limit"]
            shown = lines[first - 1 : first - 1 + limit]
            return answer(
                200, {"path": name, "first": first, "lines": shown, "total_lines": len(lines)}
            )
        old, new = body["old_string"], body["new_string"]
        if old not in text:
            error = f"old_string isn't in {name}: read it with Read and copy the text exactly."
            return answer(404, {"error": error})
        replaced = text.count(old) if body["replace_all"] else 1
        self._files[name] = text.replace(old, new, replaced).encode()
        diff = f"--- {name}\n+++ {name}\n-{old}\n+{new}\n"
        return answer(200, {"path": name, "replaced": replaced, "diff": diff})

    def _searched(self, body: Json) -> Json:
        under = [name for name in sorted(self._files) if name.startswith(body["path"])]
        if body["target"] == "files":
            named = [n for n in under if fnmatch.fnmatch(n.rsplit("/", 1)[-1], body["pattern"])]
            shown = named[body["offset"] : body["offset"] + body["limit"]]
            return {"total": len(named), "matches": [], "files": shown, "counts": {}}
        pattern = re.compile(body["pattern"], re.IGNORECASE)
        matches: list[Json] = []
        for name in under:
            for number, line in enumerate(self._files[name].decode().split("\n"), start=1):
                if pattern.search(line):
                    matches.append({"path": name, "line": number, "lines": f"{number}:{line}"})
        counts: dict[str, int] = {}
        for match in matches:
            counts[match["path"]] = counts.get(match["path"], 0) + 1
        shown = matches[body["offset"] : body["offset"] + body["limit"]]
        return {"total": len(matches), "matches": shown, "files": list(counts), "counts": counts}

    def _repository(self, body: Json) -> httpx.Response:
        prefix = str(body["path"]) + "/"
        if body["action"] == "checkout":
            for entry in body["entries"]:
                self._files[prefix + entry["path"]] = base64.b64decode(entry["content"])
            return answer(200, {"tree": body["tree"]})
        entries = [
            {
                "path": path.removeprefix(prefix),
                "mode": "100644",
                "sha": object_sha("blob", content),
                "content": base64.b64encode(content).decode(),
            }
            for path, content in self._files.items()
            if path.startswith(prefix)
        ]
        snapshot = json.dumps({"entries": entries, "tree": tree_sha(entries)}).encode()
        output = "downloads/repo-" + body["checkout_id"] + ".json"
        self._files[output] = snapshot
        return answer(
            200,
            {
                "tree": tree_sha(entries),
                "path": output,
                "digest": hashlib.sha256(snapshot).hexdigest(),
            },
        )


def answer(status: int, body: Json) -> httpx.Response:
    return httpx.Response(status, json=body)
