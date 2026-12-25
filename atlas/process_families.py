"""A process family: a program the engine starts and every process it starts in turn, stopped as one
so nothing it started outlives a time limit or the user's Stop. On Mac and Linux it is the process
group the program leads. On Windows it is a Job Object that holds the program from its first
instruction, caps each of its processes' memory, and goes with the engine if the engine dies
holding it, as a family on Mac and Linux does when asked (`Family.end_with_engine`)."""

import asyncio
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from atlas import paths

_MB = 1024 * 1024
_BACKGROUND_NICE = 10
_GUARD = 'read -r _; sleep 1; kill -s TERM -- "-$1"; sleep 1; kill -s KILL -- "-$1"'


class Family:
    """A started program's family: its pid, which on Mac and Linux is its process group's id too,
    and on Windows the Job Object that holds it, until stopped."""

    def __init__(self, leader: int, job: int | None) -> None:
        self.leader = leader
        self._job = job
        self._guard: subprocess.Popen[bytes] | None = None

    def end_with_engine(self) -> None:
        """Have the family end soon after the engine does, however the engine ends. A Job Object
        does it on Windows; on Mac and Linux a shell waits for the pipe only the engine holds to
        close, then gives the family a second to leave, asks it to and kills it."""
        if sys.platform != "win32":
            self._guard = subprocess.Popen(
                ["/bin/sh", "-c", _GUARD, "sh", str(self.leader)],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=paths.program_environment(),
                start_new_session=True,
            )

    def terminate(self) -> None:
        """Ask every process of the family to exit (SIGTERM on POSIX, Job end on Windows)."""
        if sys.platform == "win32":
            self.stop()
        else:
            with suppress(ProcessLookupError, PermissionError, OSError):
                os.killpg(self.leader, signal.SIGTERM)

    def stop(self) -> None:
        """Kill every process of the family; nothing when they are gone already."""
        if sys.platform == "win32":
            job, self._job = self._job, None
            if job is not None:
                _end(job)
        else:
            with suppress(ProcessLookupError, PermissionError, OSError):
                os.killpg(self.leader, signal.SIGKILL)
            guard, self._guard = self._guard, None
            if guard is not None:
                guard.kill()
                guard.communicate()


@dataclass(frozen=True)
class SpawnOptions:
    """Process stream and resource options for `start_sync` and `start_async`."""

    stdin: int | None = None
    stdout: int | None = subprocess.PIPE
    stderr: int | None = subprocess.STDOUT
    bufsize: int = -1
    limit: int | None = None
    memory_mb: float | None = None


_DEFAULT_SPAWN = SpawnOptions()


def start_sync(
    argv: Sequence[str],
    *,
    cwd: str | Path | None = None,
    env: Mapping[str, str],
    options: SpawnOptions = _DEFAULT_SPAWN,
) -> tuple[subprocess.Popen[bytes], Family]:
    """Start `argv` synchronously as a family's leader with an explicit `env`."""
    process = subprocess.Popen(
        list(argv),
        cwd=None if cwd is None else str(cwd),
        env=env,
        stdin=options.stdin,
        stdout=options.stdout,
        stderr=options.stderr,
        bufsize=options.bufsize,
        start_new_session=_NEW_SESSION,
        creationflags=_CREATION,
    )
    return process, _gathered(process.pid, options.memory_mb)


async def start_async(
    argv: Sequence[str],
    *,
    cwd: str | Path | None = None,
    env: Mapping[str, str],
    options: SpawnOptions = _DEFAULT_SPAWN,
) -> tuple[asyncio.subprocess.Process, Family]:
    """Start `argv` asynchronously as a family's leader with an explicit `env`."""
    cwd_str = None if cwd is None else str(cwd)
    if options.limit is None:
        process = await asyncio.create_subprocess_exec(
            *argv,
            cwd=cwd_str,
            env=env,
            stdin=options.stdin,
            stdout=options.stdout,
            stderr=options.stderr,
            start_new_session=_NEW_SESSION,
            creationflags=_CREATION,
        )
    else:
        process = await asyncio.create_subprocess_exec(
            *argv,
            cwd=cwd_str,
            env=env,
            stdin=options.stdin,
            stdout=options.stdout,
            stderr=options.stderr,
            start_new_session=_NEW_SESSION,
            creationflags=_CREATION,
            limit=options.limit,
        )
    return process, _gathered(process.pid, options.memory_mb)


async def started(
    argv: list[str], *, memory_mb: float
) -> tuple[asyncio.subprocess.Process, Family]:
    """`argv` started as a family's leader with the program environment, its input and output
    piped. On Windows each of its processes is held to `memory_mb`; on Mac and Linux the program
    caps its own memory, as a resource limit is set from inside."""
    process = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env=paths.program_environment(),
        start_new_session=_NEW_SESSION,
        creationflags=_CREATION,
    )
    if sys.platform != "win32":
        with suppress(OSError, PermissionError):
            os.setpriority(os.PRIO_PROCESS, process.pid, _BACKGROUND_NICE)
    return process, _gathered(process.pid, memory_mb)


def run(
    argv: list[str], *, given: bytes | None = None, timeout: float, memory_mb: float | None = None
) -> subprocess.CompletedProcess[bytes]:
    """`argv` run with the program environment to its end, its output read; raises TimeoutExpired
    at `timeout`. On Windows it runs as a family nested in any its caller is in, so what it starts
    stops with it, each process held to `memory_mb`. On Mac and Linux it stays in its caller's
    process group, as a group can't hold another: in the document worker's family it stops with
    that family."""
    if sys.platform != "win32":
        return subprocess.run(
            argv,
            input=given,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
            env=paths.program_environment(),
        )
    with subprocess.Popen(
        argv,
        stdin=subprocess.DEVNULL if given is None else subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=paths.program_environment(),
        creationflags=_CREATION,
    ) as process:
        family = _gathered(process.pid, memory_mb)
        try:
            output, _ = process.communicate(given, timeout=timeout)
        except subprocess.TimeoutExpired:
            family.stop()
            # Its output pipes close once nothing of the family holds them.
            process.communicate()
            raise
        finally:
            family.stop()
    return subprocess.CompletedProcess(argv, process.returncode, output)


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _BasicLimits(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _Limits(ctypes.Structure):
        """JOBOBJECT_EXTENDED_LIMIT_INFORMATION."""

        _fields_ = [
            ("BasicLimitInformation", _BasicLimits),
            ("IoInfo", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        wintypes.LPVOID,
        wintypes.DWORD,
    ]
    _kernel32.SetInformationJobObject.restype = wintypes.BOOL
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    _kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel32.TerminateJobObject.restype = wintypes.BOOL
    _kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel32.TerminateProcess.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
    # Popen keeps no handle to a suspended program's first thread, so the whole process is
    # resumed through ntdll, as psutil's resume does.
    _ntdll = ctypes.WinDLL("ntdll")
    _ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
    _ntdll.NtResumeProcess.restype = ctypes.c_long

    # Suspended until it is in its job, so nothing it starts can be outside it; with no console
    # window, as the engine has none.
    _NEW_SESSION = False
    _SUSPENDED = 0x4
    _CREATION = _SUSPENDED | subprocess.CREATE_NO_WINDOW
    _EXTENDED_LIMITS = 9
    _KILL_ON_JOB_CLOSE = 0x2000
    _PROCESS_MEMORY = 0x100
    # A process that crashes, out of memory say, ends at once instead of waiting on an error
    # report dialog nobody sees.
    _DIE_ON_UNHANDLED_EXCEPTION = 0x400
    _SET_QUOTA, _TERMINATE, _SUSPEND_RESUME = 0x0100, 0x0001, 0x0800

    def _gathered(pid: int, memory_mb: float | None) -> Family:
        limits = _Limits()
        limits.BasicLimitInformation.LimitFlags = _KILL_ON_JOB_CLOSE | _DIE_ON_UNHANDLED_EXCEPTION
        if memory_mb is not None:
            limits.BasicLimitInformation.LimitFlags |= _PROCESS_MEMORY
            limits.ProcessMemoryLimit = int(memory_mb * _MB)
        process = _kernel32.OpenProcess(_SET_QUOTA | _TERMINATE | _SUSPEND_RESUME, False, pid)
        if not process:
            raise ctypes.WinError(ctypes.get_last_error())
        job = _kernel32.CreateJobObjectW(None, None)
        try:
            if not (
                job
                and _kernel32.SetInformationJobObject(
                    job, _EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)
                )
                and _kernel32.AssignProcessToJobObject(job, process)
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            if _ntdll.NtResumeProcess(process) < 0:
                raise OSError("The program couldn't be resumed in its family.")
        except OSError:
            _kernel32.TerminateProcess(process, 1)
            if job:
                _kernel32.CloseHandle(job)
            raise
        finally:
            _kernel32.CloseHandle(process)
        return Family(pid, job)

    def _end(job: int) -> None:
        _kernel32.TerminateJobObject(job, 1)
        _kernel32.CloseHandle(job)

else:
    import signal

    _NEW_SESSION = True
    _CREATION = 0

    def _gathered(pid: int, memory_mb: float | None) -> Family:
        return Family(pid, None)
