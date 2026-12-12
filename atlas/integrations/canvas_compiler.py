"""The Canvas compiler, kept running beside the engine
(docs/adr/2026-10-31-canvases-compile-on-the-server.md): one Node process per engine process, sent
one Canvas at a time from a worker thread, and started again if it dies, takes too long or
`paths.canvas_compiler` names another one."""

import asyncio
import json
import queue
import shutil
import subprocess
import sys
import threading
import time
from contextlib import suppress
from dataclasses import dataclass, field
from typing import IO, Any

from atlas import paths

# The longest one compile may take; a cold start loads TypeScript first.
MOST_SECONDS = 60
# The longest Canvas source taken.
MOST_CHARACTERS = 200_000
# The most memory the compiler's heap may take, in MB; TypeScript loaded holds about 115.
_HEAP_MB = 512


class CompilerMissing(Exception):
    """This server has no Node to compile Canvases with, or its compiler no TypeScript."""


@dataclass(frozen=True)
class Compiled:
    module: str | None
    errors: list[dict[str, Any]] = field(default_factory=lambda: [])


class _Compiler:
    def __init__(self) -> None:
        self._process: subprocess.Popen[bytes] | None = None
        self._started: list[str] = []
        self._lock = threading.Lock()

    def compile(self, source: str) -> dict[str, Any]:
        with self._lock:
            process = self._running()
            assert process.stdin is not None and process.stdout is not None
            try:
                process.stdin.write(json.dumps({"source": source}).encode() + b"\n")
                process.stdin.flush()
                # real clock: a time limit on the compiler's answer
                return json.loads(_line(process.stdout, time.monotonic() + MOST_SECONDS))
            except TimeoutError:
                self._stop()
                raise
            except (OSError, ValueError):
                self._stop()
                raise ConnectionResetError("The Canvas compiler didn't answer.") from None

    def _running(self) -> subprocess.Popen[bytes]:
        node = shutil.which("node") or shutil.which("node", path=paths.PROGRAMS)
        if node is None:
            raise CompilerMissing("Canvases need Node on this server, and it has none.")
        script, kit = paths.canvas_compiler()
        if not any((folder / "node_modules" / "typescript").is_dir() for folder in script.parents):
            raise CompilerMissing(
                "Canvases can't be made on this Atlas: its Canvas compiler has no TypeScript."
                " Running Atlas's installer again adds it."
            )
        command = [node, f"--max-old-space-size={_HEAP_MB}", str(script), "--kit", str(kit)]
        if self._process is not None and self._process.poll() is None:
            if command == self._started:
                return self._process
            self._stop()
        flags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0)) if sys.platform == "win32" else 0
        self._process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
            env=paths.program_environment(),
            creationflags=flags,
        )
        self._started = command
        return self._process

    def _stop(self) -> None:
        if self._process is not None and self._process.poll() is None:
            self._process.kill()
            self._process.wait()
        self._process = None


def _line(pipe: IO[bytes], deadline: float) -> bytes:
    """One answer line, read on a thread of its own: Windows can't wait on a pipe with a time limit
    (`select` takes only sockets there)."""
    answer: queue.SimpleQueue[bytes] = queue.SimpleQueue()

    def read() -> None:
        line = b""
        with suppress(OSError):
            while not line.endswith(b"\n") and (chunk := pipe.read(1 << 20)):
                line += chunk
        answer.put(line)

    threading.Thread(target=read, daemon=True).start()
    try:
        # real clock: a time limit on the compiler's answer
        line = answer.get(timeout=max(0, deadline - time.monotonic()))
    except queue.Empty:
        raise TimeoutError from None
    if not line.endswith(b"\n"):
        raise ConnectionResetError
    return line


_compiler = _Compiler()


async def compile_canvas(source: str) -> Compiled:
    """`source` type-checked and compiled. Raises CompilerMissing, TimeoutError when it takes
    longer than a compile may, and ConnectionResetError when the compiler dies on it twice."""
    if len(source) > MOST_CHARACTERS:
        return Compiled(
            module=None,
            errors=[{"line": None, "column": None, "message": "This Canvas is too long."}],
        )
    try:
        answer = await asyncio.to_thread(_compiler.compile, source)
    except ConnectionResetError:
        answer = await asyncio.to_thread(_compiler.compile, source)
    if answer.get("ok"):
        return Compiled(module=str(answer["module"]))
    return Compiled(module=None, errors=list(answer.get("errors") or []))
