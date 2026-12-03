import subprocess
import sys
import threading
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from atlas.file_locks import LockFile, Mode
from tests.waits import HANG_GUARD, quiet_for, until

# Another process holding the lock in argv[2] until it is told to let go, then until told to end.
_HOLDER = (
    "import sys\n"
    "from pathlib import Path\n"
    "from atlas.file_locks import LockFile\n"
    "lock = LockFile(Path(sys.argv[1]))\n"
    "lock.take(sys.argv[2])\n"
    "print('held', flush=True)\n"
    "sys.stdin.readline()\n"
    "lock.close()\n"
    "print('let go', flush=True)\n"
    "sys.stdin.readline()\n"
)


class _Holder:
    def __init__(self, process: subprocess.Popen[str]) -> None:
        self._process = process

    def say(self, line: str) -> str:
        assert self._process.stdin is not None and self._process.stdout is not None
        if line:
            self._process.stdin.write(line + "\n")
            self._process.stdin.flush()
        return self._process.stdout.readline().strip()

    def kill(self) -> None:
        self._process.kill()


@contextmanager
def _another_process_holding(path: Path, mode: Mode) -> Generator[_Holder]:
    process = subprocess.Popen(
        [sys.executable, "-c", _HOLDER, str(path), mode],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    holder = _Holder(process)
    try:
        assert holder.say("") == "held"
        yield holder
    finally:
        process.kill()
        process.communicate(timeout=HANG_GUARD)


def _takes(path: Path, mode: Mode) -> bool:
    with LockFile(path) as lock:
        return lock.take(mode, wait=False)


def test_an_exclusive_holder_keeps_every_other_process_out_until_it_lets_go(tmp_path: Path) -> None:
    path = tmp_path / "work.lock"
    with _another_process_holding(path, "exclusive") as holder:
        assert not _takes(path, "exclusive")
        assert not _takes(path, "shared")
        assert holder.say("let go") == "let go"
        assert _takes(path, "exclusive")


def test_shared_holders_let_each_other_in_but_not_an_exclusive_one(tmp_path: Path) -> None:
    path = tmp_path / "work.lock"
    with _another_process_holding(path, "shared"):
        assert _takes(path, "shared")
        assert not _takes(path, "exclusive")


def test_a_waiting_take_gets_the_lock_once_the_other_process_lets_go(tmp_path: Path) -> None:
    path = tmp_path / "work.lock"
    took = threading.Event()

    def take() -> None:
        with LockFile(path) as lock:
            lock.take()
            took.set()

    with _another_process_holding(path, "exclusive") as holder:
        waiting = threading.Thread(target=take)
        waiting.start()
        assert quiet_for(0.2, took.is_set)
        holder.say("let go")
        waiting.join(HANG_GUARD)
        assert took.is_set()


def test_the_lock_goes_with_a_process_that_ends_without_letting_go(tmp_path: Path) -> None:
    path = tmp_path / "work.lock"
    with _another_process_holding(path, "exclusive") as holder:
        holder.kill()
        until(lambda: _takes(path, "exclusive"))
