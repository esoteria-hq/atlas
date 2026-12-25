"""Remote external coding harness subprocess runner for headless `atlas node` workers."""

from __future__ import annotations

import asyncio
import contextlib
import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from atlas import config_coding_agents, process_families
from atlas.api.contracts.code_remote_ops import (
    CodeExternalPollParams,
    CodeExternalPollResult,
    CodeExternalStartParams,
    CodeExternalStartResult,
    CodeExternalStdinParams,
    CodeExternalStdinResult,
    CodeExternalStopParams,
    CodeExternalStopResult,
)
from atlas.coding_agent_kinds import validate_harness_args, validate_harness_command
from atlas.config_coding_agents import CodeHarnessDescriptor
from atlas.harness.code_external_drivers import TurnLaunchConfig, build_driver
from atlas.harness.code_external_harness import build_child_environment
from atlas.tools.code_local_exec import resolve_workspace_root

type JsonObject = dict[str, Any]

_EXTERNAL_STDOUT_LIMIT = 4 * 1024 * 1024
_EXTERNAL_CANCEL_GRACE_S = 0.5
_EXTERNAL_SHUTDOWN_GRACE_S = 2.0
_MAX_FINISHED_EXTERNAL_JOBS = 32


@dataclass
class _RemoteExternalJob:
    job_id: str
    proc: asyncio.subprocess.Process
    family: process_families.Family
    cond: asyncio.Condition = field(default_factory=asyncio.Condition)
    lines: list[str] = field(default_factory=list[str])
    running: bool = True
    exit_code: int | None = None
    reader: asyncio.Task[None] | None = None


async def _write_lines_to_stdin(
    stdin: asyncio.StreamWriter | None, lines: Sequence[str], *, close_stdin: bool = False
) -> int:
    written = 0
    if stdin is not None and not stdin.is_closing():
        for line in lines:
            encoded = (line.rstrip("\r\n") + "\n").encode("utf-8")
            with contextlib.suppress(BrokenPipeError, ConnectionResetError, OSError):
                stdin.write(encoded)
                await stdin.drain()
                written += 1
        if close_stdin:
            with contextlib.suppress(OSError):
                stdin.close()
    return written


async def _stop_external_job(
    job: _RemoteExternalJob, cancel_lines: Sequence[str] = ()
) -> int | None:
    if cancel_lines and job.proc.returncode is None:
        await _write_lines_to_stdin(job.proc.stdin, cancel_lines, close_stdin=True)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(job.proc.wait(), timeout=_EXTERNAL_CANCEL_GRACE_S)
    elif job.proc.stdin is not None and not job.proc.stdin.is_closing():
        with contextlib.suppress(OSError):
            job.proc.stdin.close()
    if job.proc.returncode is None:
        job.family.terminate()
        try:
            await asyncio.wait_for(job.proc.wait(), timeout=_EXTERNAL_SHUTDOWN_GRACE_S)
        except TimeoutError:
            job.family.stop()
            with contextlib.suppress(OSError):
                await job.proc.wait()
        else:
            job.family.stop()
    else:
        job.family.stop()
    if job.reader is not None and not job.reader.done():
        job.reader.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await job.reader
    async with job.cond:
        job.running = False
        job.exit_code = job.proc.returncode
        job.cond.notify_all()
    return job.exit_code


class RemoteExternalRunner:
    """Owns running external coding CLI subprocesses on one `atlas node` worker."""

    def __init__(self) -> None:
        self._jobs: dict[str, _RemoteExternalJob] = {}

    async def close_all(self) -> None:
        """Terminate all active external harness process families cleanly."""
        jobs = list(self._jobs.values())
        self._jobs.clear()
        for job in jobs:
            with contextlib.suppress(Exception):
                await _stop_external_job(job)

    def _prune_finished(self) -> None:
        finished = [jid for jid, job in self._jobs.items() if not job.running]
        while len(finished) > _MAX_FINISHED_EXTERNAL_JOBS:
            self._jobs.pop(finished.pop(0), None)

    async def _drain_stdout(self, job: _RemoteExternalJob) -> None:
        assert job.proc.stdout is not None
        try:
            while True:
                raw = await job.proc.stdout.readline()
                if not raw:
                    break
                text = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                async with job.cond:
                    job.lines.append(text)
                    job.cond.notify_all()
            with contextlib.suppress(OSError):
                await job.proc.wait()
        finally:
            job.family.stop()
            async with job.cond:
                job.running = False
                job.exit_code = job.proc.returncode
                job.cond.notify_all()

    async def start(self, params: CodeExternalStartParams) -> JsonObject:
        if (cmd_err := validate_harness_command(params.command)) is not None:
            raise ValueError(cmd_err)
        if (args_err := validate_harness_args(params.args)) is not None:
            raise ValueError(args_err)
        workspace = await asyncio.to_thread(resolve_workspace_root, params.workspace)
        binary = await asyncio.to_thread(
            config_coding_agents.find_code_harness_binary, params.command
        )
        if binary is None:
            raise FileNotFoundError(
                f"{params.harness_name} isn't installed on this computer. "
                f"Install `{params.command}` or switch back to Atlas Code."
            )
        descriptor = CodeHarnessDescriptor(
            id=params.harness_id,
            name=params.harness_name,
            kind=params.kind,
            command=params.command,
            args=tuple(params.args),
            default_model=params.default_model,
        )
        cfg = TurnLaunchConfig(
            descriptor=descriptor,
            binary=str(binary),
            prompt=params.prompt,
            workspace_root=str(workspace),
            approval_mode=params.approval_mode,
            model_override=params.model_override,
            external_session_id=params.external_session_id,
        )
        spec, _ = build_driver(cfg)
        options = process_families.SpawnOptions(
            stdin=asyncio.subprocess.PIPE
            if spec.keep_stdin_open or spec.told is not None
            else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            limit=_EXTERNAL_STDOUT_LIMIT,
        )
        proc, family = await process_families.start_async(
            spec.argv,
            cwd=workspace,
            env=build_child_environment(spec.extra_env),
            options=options,
        )
        initial_lines = [
            json.dumps(item, separators=(",", ":"), ensure_ascii=False)
            for item in spec.initial_stdin
        ]
        if initial_lines:
            await _write_lines_to_stdin(proc.stdin, initial_lines, close_stdin=False)
        if spec.told is not None and proc.stdin is not None:
            with contextlib.suppress(BrokenPipeError, ConnectionResetError, OSError):
                proc.stdin.write(spec.told.encode("utf-8"))
                await proc.stdin.drain()
            with contextlib.suppress(OSError):
                proc.stdin.close()
        self._prune_finished()
        job_id = f"ext-{uuid.uuid4().hex[:12]}"
        job = _RemoteExternalJob(job_id=job_id, proc=proc, family=family)
        job.reader = asyncio.Task(self._drain_stdout(job), loop=asyncio.get_running_loop())
        self._jobs[job_id] = job
        return CodeExternalStartResult(job_id=job_id, running=job.running).model_dump(mode="json")

    async def poll(self, params: CodeExternalPollParams) -> JsonObject:
        job = self._jobs.get(params.job_id)
        if job is None:
            raise KeyError(f"External harness job {params.job_id!r} not found.")
        loop = asyncio.get_running_loop()
        deadline = loop.time() + params.seconds  # real clock: a timeout
        async with job.cond:
            while len(job.lines) <= params.cursor and job.running:
                remaining = deadline - loop.time()  # real clock: a timeout
                if remaining <= 0:
                    break
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(job.cond.wait(), timeout=remaining)
            chunk = job.lines[params.cursor :]
            next_cursor = params.cursor + len(chunk)
            running = job.running
            exit_code = job.exit_code
        return CodeExternalPollResult(
            job_id=params.job_id,
            lines=chunk,
            next_cursor=next_cursor,
            running=running,
            exit_code=exit_code,
        ).model_dump(mode="json")

    async def stdin(self, params: CodeExternalStdinParams) -> JsonObject:
        job = self._jobs.get(params.job_id)
        if job is None:
            raise KeyError(f"External harness job {params.job_id!r} not found.")
        written = await _write_lines_to_stdin(
            job.proc.stdin, params.lines, close_stdin=params.close_stdin
        )
        return CodeExternalStdinResult(
            job_id=params.job_id, written=written, running=job.running
        ).model_dump(mode="json")

    async def stop(self, params: CodeExternalStopParams) -> JsonObject:
        job = self._jobs.pop(params.job_id, None)
        if job is None:
            return CodeExternalStopResult(
                job_id=params.job_id, stopped=False, exit_code=None
            ).model_dump(mode="json")
        exit_code = await _stop_external_job(job, params.cancel_lines)
        return CodeExternalStopResult(
            job_id=params.job_id, stopped=True, exit_code=exit_code
        ).model_dump(mode="json")
