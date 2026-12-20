"""Engine-local shell execution and background job lifecycle for Atlas Code.

Uses `subprocess.Popen` + a daemon pipe reader thread + `threading.Condition.wait_for` for
background jobs so there are zero unowned asyncio tasks (`check_background_tasks.py`) and zero
real-clock polling loops (`TID251` / `check_clock_reads.py`).
"""

from __future__ import annotations

import asyncio
import codecs
import contextlib
import re
import subprocess
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from atlas import process_families
from atlas.tools.code_local_exec import (
    resolve_workspace_path,
    resolve_workspace_root,
    spill_if_large,
)
from atlas.tools.code_local_sandbox import SandboxPlan, build_shell_invocation

type JsonObject = dict[str, Any]
_STREAM_READ_BYTES = 1024


@dataclass(frozen=True)
class ShellRunOptions:
    """Execution parameters for `run_shell`."""

    seconds: int = 120
    background: bool = False
    unsandboxed: bool = False
    cwd: str | None = None
    # Shown each piece of a command's output as it arrives, on the event loop.
    on_output: Callable[[str], None] | None = None


@dataclass(frozen=True)
class ShellCheckOptions:
    """Wait/filter parameters for `check_shell`."""

    seconds: int = 30
    pattern: str | None = None


@dataclass
class _LocalShellJob:
    job_id: str
    workspace_root: Path
    proc: subprocess.Popen[bytes]
    family: process_families.Family
    sandboxed: bool = False
    on_output: Callable[[str], None] | None = None
    loop: asyncio.AbstractEventLoop | None = None
    chunks: list[str] = field(default_factory=list[str])
    cond: threading.Condition = field(default_factory=threading.Condition)
    done: bool = False

    def output_text(self) -> str:
        with self.cond:
            return "".join(self.chunks)

    def start_reader(self) -> None:
        thread = threading.Thread(
            target=self._pump_output, name=f"atlas-code-{self.job_id}", daemon=True
        )
        thread.start()

    def _record_and_emit(self, text: str) -> None:
        if not text:
            return
        with self.cond:
            self.chunks.append(text)
            self.cond.notify_all()
        if self.on_output is None:
            return
        if self.loop is not None:
            if not self.loop.is_closed():
                with contextlib.suppress(RuntimeError):
                    self.loop.call_soon_threadsafe(self.on_output, text)
            return
        self.on_output(text)

    def _pump_output(self) -> None:
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        try:
            stream = self.proc.stdout
            if stream is not None:
                while chunk := stream.read(_STREAM_READ_BYTES):
                    self._record_and_emit(decoder.decode(chunk))
                self._record_and_emit(decoder.decode(b"", final=True))
            self.proc.wait()
        finally:
            self.family.stop()
            with self.cond:
                self.done = True
                self.cond.notify_all()

    def wait_until(self, timeout_s: float, compiled: re.Pattern[str] | None) -> None:
        def _ready() -> bool:
            if self.done:
                return True
            return compiled is not None and compiled.search("".join(self.chunks)) is not None

        with self.cond:
            self.cond.wait_for(_ready, timeout=timeout_s)


_JOBS: dict[str, _LocalShellJob] = {}


class _OutputRead:
    """A foreground command's output read as it arrives: kept whole, and each piece shown to
    `on_output` decoded (a character split across reads waits for its end)."""

    def __init__(self, on_output: Callable[[str], None] | None) -> None:
        self._on_output = on_output
        self._chunks: list[bytes] = []
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")

    async def until_closed(self, proc: asyncio.subprocess.Process) -> None:
        """Read until the command's output closes, then wait for it to exit. Cancelling it keeps
        what was read; reading again goes on from there."""
        stream = proc.stdout
        if stream is not None:
            while chunk := await stream.read(_STREAM_READ_BYTES):
                self._chunks.append(chunk)
                if self._on_output is not None and (shown := self._decoder.decode(chunk)):
                    self._on_output(shown)
            if self._on_output is not None and (tail := self._decoder.decode(b"", final=True)):
                self._on_output(tail)
        await proc.wait()

    def text(self) -> str:
        return b"".join(self._chunks).decode("utf-8", errors="replace")


def _spawn_background_job(
    root: Path,
    work_dir: Path,
    plan: SandboxPlan,
    *,
    on_output: Callable[[str], None] | None = None,
    loop: asyncio.AbstractEventLoop | None = None,
) -> _LocalShellJob:
    proc, family = process_families.start_sync(
        plan.argv,
        cwd=work_dir,
        env=plan.env,
        options=process_families.SpawnOptions(
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
        ),
    )
    job_id = f"job-{uuid.uuid4().hex[:12]}"
    job = _LocalShellJob(
        job_id=job_id,
        workspace_root=root,
        proc=proc,
        family=family,
        sandboxed=plan.sandboxed,
        on_output=on_output,
        loop=loop,
    )
    job.start_reader()
    return job


_ANSI_ESCAPE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\))")


def strip_ansi(text: str) -> str:
    """Remove ANSI CSI/OSC escape sequences from terminal output."""
    return _ANSI_ESCAPE.sub("", text) if "\x1b" in text else text


def _run_background_shell_spill(root: Path, raw: str) -> tuple[str, bool, str | None]:
    return spill_if_large(root, "shell", strip_ansi(raw))


async def _run_background_shell(
    root: Path,
    work_dir: Path,
    plan: SandboxPlan,
    opts: ShellRunOptions,
) -> JsonObject:
    loop = asyncio.get_running_loop()
    job = await asyncio.to_thread(
        _spawn_background_job,
        root,
        work_dir,
        plan,
        on_output=opts.on_output,
        loop=loop,
    )
    job_id = job.job_id
    _JOBS[job_id] = job
    if opts.seconds > 0:
        await asyncio.to_thread(job.wait_until, float(opts.seconds), None)
    finished = job.done
    if finished:
        _JOBS.pop(job_id, None)
    shown, truncated, spilled_path = _run_background_shell_spill(root, job.output_text())
    return {
        "job_id": job_id,
        "running": not finished,
        "exit_code": job.proc.returncode if finished else None,
        "output": shown,
        "timed_out": False,
        "truncated": truncated,
        "sandboxed": job.sandboxed,
        "spilled_path": spilled_path,
    }


async def run_shell(
    workspace: str | Path,
    command: str,
    options: ShellRunOptions | None = None,
) -> JsonObject:
    """Run a shell command locally inside `workspace`, foreground or background."""
    opts = options or ShellRunOptions()
    root = resolve_workspace_root(workspace)
    work_dir, _ = resolve_workspace_path(root, opts.cwd or ".", must_exist=True)
    if not work_dir.is_dir():
        raise NotADirectoryError(f"cwd is not a directory: {opts.cwd}")

    plan = await asyncio.to_thread(
        build_shell_invocation, root, work_dir, command, unsandboxed=opts.unsandboxed
    )

    if opts.background:
        return await _run_background_shell(root, work_dir, plan, opts)

    proc, family = await process_families.start_async(
        plan.argv,
        cwd=work_dir,
        env=plan.env,
        options=process_families.SpawnOptions(
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        ),
    )
    read = _OutputRead(opts.on_output)
    timed_out = False
    try:
        timeout = opts.seconds if opts.seconds > 0 else None
        await asyncio.wait_for(read.until_closed(proc), timeout=timeout)
    except TimeoutError:
        timed_out = True
        family.terminate()
        try:
            await asyncio.wait_for(read.until_closed(proc), timeout=2)
        except TimeoutError:
            family.stop()
            await read.until_closed(proc)
    except asyncio.CancelledError:
        family.stop()
        raise
    finally:
        family.stop()

    raw_out = strip_ansi(read.text())
    shown, truncated, spilled_path = spill_if_large(root, "shell", raw_out)
    return {
        "job_id": None,
        "running": False,
        "exit_code": proc.returncode,
        "output": shown,
        "timed_out": timed_out,
        "truncated": truncated,
        "sandboxed": plan.sandboxed,
        "spilled_path": spilled_path,
    }


async def check_shell(
    job_id: str,
    options: ShellCheckOptions | None = None,
) -> JsonObject:
    """Poll or wait on a local background shell job without real-clock sleep loops."""
    opts = options or ShellCheckOptions()
    job = _JOBS.get(job_id)
    if job is None:
        raise KeyError(f"Unknown background shell job: {job_id}")
    compiled: re.Pattern[str] | None = None
    if opts.pattern is not None:
        try:
            compiled = re.compile(opts.pattern, re.MULTILINE)
        except re.error as err:
            raise ValueError(f"Invalid pattern regex: {err}") from err

    if opts.seconds > 0 and not job.done:
        await asyncio.to_thread(job.wait_until, float(opts.seconds), compiled)

    finished = job.done
    if finished:
        _JOBS.pop(job_id, None)
    shown, truncated, spilled_path = _run_background_shell_spill(
        job.workspace_root, job.output_text()
    )
    return {
        "job_id": job_id,
        "running": not finished,
        "exit_code": job.proc.returncode if finished else None,
        "output": shown,
        "timed_out": False,
        "truncated": truncated,
        "sandboxed": job.sandboxed,
        "spilled_path": spilled_path,
    }


async def stop_shell(job_id: str) -> JsonObject:
    """Terminate a running local background shell job and its process group."""
    job = _JOBS.pop(job_id, None)
    if job is None:
        raise KeyError(f"Unknown background shell job: {job_id}")
    if not job.done:
        job.family.terminate()
        await asyncio.to_thread(job.wait_until, 2.0, None)
        if not job.done:
            job.family.stop()
            await asyncio.to_thread(job.wait_until, 2.0, None)
    shown, truncated, spilled_path = _run_background_shell_spill(
        job.workspace_root, job.output_text()
    )
    return {
        "job_id": job_id,
        "stopped": True,
        "output": shown,
        "exit_code": job.proc.returncode,
        "truncated": truncated,
        "spilled_path": spilled_path,
    }
