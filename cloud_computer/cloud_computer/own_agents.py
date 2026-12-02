"""What the user's own coding agents (Claude Code, `claude_code.py`; Codex, `codex.py`) share as a
coding job runs them (`own_agent_jobs.py`): each installed on first use in the home folder from a
lockfile the release carries (no image carries them, and the version is the lockfile's), each job
one live session: one process that stays up while the job works, told JSON lines on its standard
input and writing its own JSON lines, and how its work went read back from those lines.

`Program` is what a job needs of one: its command, the lines that tell it something (a new turn,
or a steer into the running one), interrupt its turn or answer its own requests, whether it is
idle, how its last turn went, the sign of a refused sign-in while it still runs, and its lines as
the job's transcript keeps messages.

A task's command gets no standard input from the service, so the command feeds the program from
the job's inbox (`inbox_reader`): numbered files the service uploads beside the job's output, each
read once and in order while the program lives."""

import json
import shlex
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any, ClassVar, Literal, Protocol, cast

from cloud_computer.opencode import SKILLS

# The line a command writes in place of the program's output when it couldn't install it.
NOT_INSTALLED = {"type": "atlas", "subtype": "not_installed"}

type Trouble = Literal["not_installed", "not_signed_in", "bad_key"]
type Line = dict[str, Any]
# How often the inbox is looked at for the service's next file, in seconds.
_INBOX_EVERY = 0.2


@dataclass(frozen=True)
class Install:
    """How a job gets the program: from the lockfile in `package` with `npm`, given the coding
    skills in `skills`."""

    package: Path
    npm: str = "npm"
    skills: Path = SKILLS

    @cached_property
    def version(self) -> str:
        """The version the lockfile pins: its own package's, the one dependency it names."""
        lock = json.loads((self.package / "package-lock.json").read_text())
        packages = cast(dict[str, dict[str, Any]], lock.get("packages") or {})
        (name,) = cast(dict[str, str], packages.get("", {}).get("dependencies") or {})
        return str(packages[f"node_modules/{name}"]["version"])


@dataclass(frozen=True)
class Outcome:
    state: Literal["done", "failed", "stopped"]
    error: str | None = None
    trouble: Trouble | None = None
    session: str | None = None


@dataclass(frozen=True)
class Shown:
    """An image a message shows the program: its full path where the program runs, its type, and
    its bytes for a program told images inline."""

    path: str
    media_type: str
    data: bytes


class Program(Protocol):
    """One of the user's own coding agents, as a coding job runs it."""

    # The agent a start names, and its name in the job's words.
    agent: ClassVar[str]
    name: ClassVar[str]
    # The variable the user's key comes in, and whether a job can't start without it (Claude
    # Code, which has no sign-in kept on the machine).
    key: ClassVar[str]
    needs_key: ClassVar[bool]
    # The user's command secrets it is given (its key, the base address it is pointed at); no
    # other reaches it.
    secrets: ClassVar[tuple[str, ...]]

    def new_session(self) -> str | None:
        """The session a job's first process starts, or None when the program names its own."""
        ...

    def command(
        self,
        *,
        directory: str,
        inbox: str,
        output: str,
        log: str,
        session: str | None,
        resume: bool,
        brief: str,
        model: str | None = None,
    ) -> str:
        """The terminal command of the job's process in `directory`: told the lines of the inbox
        files `inbox` names (`inbox_reader`), starting `session` or taking it up again (`resume`),
        its JSON lines added to `output` and anything else to `log`, on `model` when the user asked
        for one. Paths in the home folder start `$HOME/`."""
        ...

    def opening(
        self,
        said: list[Line],
        *,
        directory: str,
        session: str | None,
        resume: bool,
        brief: str,
        model: str | None,
    ) -> list[Line] | None:
        """The lines a process is told first, before any message, once it has said `said`; None
        while it isn't ready for them."""
        ...

    def tell(
        self, said: list[Line], number: int, text: str, shown: list[Shown]
    ) -> list[Line] | None:
        """The lines telling it `text` and the images `shown` now, the process having said `said`:
        a new turn when it is idle, else a steer into the running turn. `number` names this
        telling among the process's. None while it can't be told yet."""
        ...

    def interrupt(self, said: list[Line], number: int) -> list[Line]:
        """The lines that stop its running turn, keeping its session; none when no turn runs."""
        ...

    def answers(self, said: list[Line], answered: set[str]) -> list[tuple[str, Line]]:
        """Its own requests not yet `answered`, each with the line answering it: the job runs it
        without asking, so whatever it asks is refused and it carries on."""
        ...

    def idle(self, said: list[Line], told: int) -> bool:
        """Whether every one of the `told` tellings was taken and no turn runs."""
        ...

    def session(self, said: list[Line]) -> str | None:
        """The session its lines name, once they name one."""
        ...

    def outcome(self, said: list[Line], *, stopped: bool) -> Outcome:
        """How its last turn went, from what the process said (`stopped` when its command was
        stopped or ended before the turn did)."""
        ...

    def refused(self, said: list[Line]) -> Trouble | None:
        """Whether its key or sign-in was already refused while it still runs, so the job can end
        now rather than after the program's own retries."""
        ...

    def messages(self, said: list[Line]) -> list[dict[str, Any]]:
        """The job's messages, oldest first, from every line its processes said, in OpenCode's
        shape (`info.role`, and parts of text, reasoning and tools): what it was told, as it took
        it, and what it said and did."""
        ...


def installed(home_folder: str, version: str) -> str:
    """The pinned version's folder, `home_folder` being where it lives in the home folder."""
    return f"$HOME/{home_folder}/{version}"


def install_or_mark(install: Install, pinned: str, binary: str, *, output: str, log: str) -> str:
    """Shell that installs the program into `pinned` from the lockfile when the one installed there
    differs or its `binary` (under `node_modules/.bin`) is missing, its words added to `log`; when
    it can't, the line `NOT_INSTALLED` is added to `output` and the command exits 3."""
    package = shlex.quote(str(install.package))
    lockfile = f"{package}/package-lock.json"
    staged = f'"{pinned}.new"'
    npm = shlex.quote(install.npm)
    setup = (
        f'if ! cmp -s {lockfile} "{pinned}/package-lock.json"'
        f' || [ ! -x "{pinned}/node_modules/.bin/{binary}" ]; then'
        f" rm -rf {staged} && mkdir -p {staged}"
        f" && cp {package}/package.json {lockfile} {staged}/"
        f" && {npm} ci --omit=dev --no-audit --no-fund --loglevel=error"
        f" --cache {staged}/.npm --prefix {staged}"
        f' && rm -rf {staged}/.npm "{pinned}" && mv {staged} "{pinned}"; fi'
    )
    marker = shlex.quote(json.dumps(NOT_INSTALLED))
    return f'{{ {setup}; }} >>"{log}" 2>&1 || {{ echo {marker} >>"{output}"; exit 3; }}'


def inbox_file(inbox: str, number: int) -> str:
    """The `number`th file of the inbox `inbox` (numbered from 1)."""
    return f"{inbox}-{number}.jsonl"


def inbox_reader(inbox: str) -> str:
    """Bash that writes the inbox's files to its output in order (`inbox_file`; `inbox` starts
    `$HOME/`), each as soon as it is there and then removed, for as long as the command's own
    process lives: the command `exec`s the program reading it (`< <(…)`), so `$$` is the program,
    and the reader ends with it rather than keeping the command's output open."""
    numbered = inbox_file(inbox, 1).removesuffix("1.jsonl")
    return (
        f'n=1; while kill -0 $$ 2>/dev/null; do f="{numbered}$n.jsonl";'
        f' if [ -f "$f" ]; then cat "$f" && rm -f "$f"; n=$((n + 1)); else sleep {_INBOX_EVERY};'
        " fi; done 2>/dev/null"
    )


def lines(said: list[Line]) -> bytes:
    """Lines as an inbox file holds them."""
    return "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in said).encode()


def events(data: bytes) -> list[Line]:
    """The program's JSON lines, each an event; anything else is left out."""
    found: list[Line] = []
    for line in data.decode(errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            found.append(cast(Line, event))
    return found
