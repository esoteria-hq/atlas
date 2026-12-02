"""The terminal of the fake cloud computer (`tests.fakes.fake_cloud_computer`): the commands a
test scripts and the receipts the service keeps of each one started, as that module's docstring
describes them."""

from collections.abc import Callable
from typing import Any, Literal

import httpx

from tests.fakes.fake_cloud_computer_files import answer
from tests.fakes.fake_openai import Hold

type Json = dict[str, Any]


class FakeTerminal:
    """What `FakeCloudComputer` keeps of commands."""

    # The fake's other parts: a coding job's command and a command's `rm -rf --`.
    _coding_command: Callable[[str], None]
    _removed_by: Callable[[str], None]

    def __init__(self) -> None:
        super().__init__()
        self._commands: dict[str, Json] = {}
        self._command_fragments: list[tuple[str, Json]] = []
        self._managed_commands: dict[str, Json] = {}
        # Background commands still running, by command, and each started one's id and watch.
        self._kept_running: set[str] = set()
        self._started_ids: dict[str, str] = {}
        self._watches: dict[str, str | None] = {}
        self._ended: set[str] = set()
        self.command_hold: Hold | None = None

    def command_containing(self, fragment: str, *, output: str, exit_code: int = 0) -> None:
        """Script a terminal response without prescribing an exact shell implementation."""
        self._command_fragments.append(
            (
                fragment,
                {
                    "exit_code": exit_code,
                    "output": output,
                    "timed_out": False,
                    "stopped": False,
                    "cut": False,
                },
            )
        )

    def command(
        self,
        command: str,
        *,
        exit_code: int | None,
        output: str,
        timed_out: bool = False,
        cut: bool = False,
        status: Literal["completed", "unknown"] = "completed",
    ) -> None:
        """Script terminal output and its managed receipt; other commands complete with exit 0."""
        self._commands[command] = {
            "status": status,
            "exit_code": exit_code,
            "output": output,
            "timed_out": timed_out,
            "stopped": False,
            "cut": cut,
        }

    def background_command(self, command: str, *, output: str = "") -> None:
        """Script `command` to keep running once started, its status read as running."""
        self.command(command, exit_code=None, output=output)
        self._kept_running.add(command)

    def print_line(self, command: str, line: str) -> None:
        """The running `command` prints `line`; its first line holding its watch's text (any of
        its `|` alternatives, in any case, as the service matches it) is saved."""
        receipt = self._managed_commands[self._started_ids[command]]
        receipt["output"] += line + "\n"
        watch = self._watches[command]
        texts = [each.strip().casefold() for each in (watch or "").split("|") if each.strip()]
        if receipt.get("watched") is None and any(text in line.casefold() for text in texts):
            receipt["watched"] = line

    def end_command(self, command: str, *, exit_code: int, output: str) -> None:
        """The background `command` ends with `exit_code`, its whole output `output`."""
        self._kept_running.discard(command)
        self._ended.add(command)
        receipt = self._managed_commands[self._started_ids[command]]
        receipt.update(
            status="completed" if exit_code == 0 else "failed", exit_code=exit_code, output=output
        )

    def _terminal(self, path: str, body: Json) -> httpx.Response:
        self._coding_command(body["command"])
        self._removed_by(body["command"])
        ran = {
            "exit_code": 0,
            "output": "",
            "timed_out": False,
            "stopped": False,
            "cut": False,
        }
        result = self._commands.get(
            body["command"],
            next(
                (
                    result
                    for fragment, result in self._command_fragments
                    if fragment in body["command"]
                ),
                ran,
            ),
        )
        if path == "/terminal/start":
            running = self.command_hold or body["command"] in self._kept_running
            result = {
                "watched": None,
                **result,
                "command": body["command"],
                "command_id": body["command_id"],
                "status": "running" if running else result.get("status", "completed"),
            }
            result = self._managed_commands.setdefault(body["command_id"], result)
            self._started_ids[body["command"]] = body["command_id"]
            self._watches[body["command"]] = body.get("watch")
            result = {k: v for k, v in result.items() if k != "command"}
        return answer(200, result)

    def _terminal_status(self, body: Json) -> httpx.Response:
        result = self._managed_commands[body["command_id"]]
        command = result["command"]
        if command not in self._kept_running and command not in self._ended:
            result["status"] = "completed"
        return answer(200, {k: v for k, v in result.items() if k != "command"})
