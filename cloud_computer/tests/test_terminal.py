"""The terminal: commands run in the work folder, with their exit code and output; a timeout or
the session's Stop kills the command and everything it started; sessions run commands at once."""

import os
import threading
import time
from pathlib import Path

from fastapi.testclient import TestClient

from tests.conftest import ASKER

type Json = dict[str, object]


def run(service: TestClient, command: str, timeout: int = 30, session_id: str = "s1") -> Json:
    asker = {"session_id": session_id, "trigger": "chat"}
    response = service.post("/terminal/run", json={"command": command, "timeout": timeout, **asker})
    assert response.status_code == 200, response.json()
    return response.json()


def test_a_command_runs_in_the_work_folder_and_answers_its_exit_code_and_output(
    service: TestClient, data_dir: Path
) -> None:
    ran = run(service, "pwd; echo done >&2; exit 3")

    assert ran == {
        "exit_code": 3,
        "output": f"{(data_dir / 'work').resolve()}\ndone\n",
        "timed_out": False,
        "stopped": False,
        "cut": False,
    }


def test_the_work_folder_can_read_what_the_browser_downloaded(
    service: TestClient, data_dir: Path
) -> None:
    (data_dir / "downloads" / "leads.csv").write_text("name\nPriya\n")

    ran = run(service, "tail -n 1 ../downloads/leads.csv")

    assert ran["output"] == "Priya\n"


def test_a_timeout_kills_the_command_and_everything_it_started(
    service: TestClient, data_dir: Path
) -> None:
    started = time.monotonic()

    ran = run(service, "sleep 300 & echo $! > child.pid; sleep 300", timeout=1)

    assert ran["timed_out"] is True
    assert time.monotonic() - started < 5
    child = int((data_dir / "work" / "child.pid").read_text())
    assert _stops(child)


def test_stop_kills_the_sessions_running_commands(service: TestClient) -> None:
    answers: list[Json] = []
    running = threading.Thread(
        target=lambda: answers.append(run(service, "sleep 300", session_id="stopping"))
    )
    running.start()
    time.sleep(0.5)

    service.post("/terminal/stop", json={"session_id": "stopping", "trigger": "chat"})
    running.join(timeout=5)

    assert answers[0]["stopped"] is True


def test_several_sessions_run_commands_at_once(service: TestClient) -> None:
    started = time.monotonic()
    threads = [
        threading.Thread(target=run, args=(service, "sleep 2"), kwargs={"session_id": f"s{n}"})
        for n in range(3)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    # One after another would take 6 s.
    assert time.monotonic() - started < 4.5


def test_a_flood_of_output_is_cut(service: TestClient) -> None:
    ran = run(service, "yes 0123456789 | head -c 3000000")

    assert ran["cut"] is True
    assert len(str(ran["output"])) == 1_000_000


def test_a_timeout_longer_than_one_hour_is_refused(service: TestClient) -> None:
    response = service.post("/terminal/run", json={"command": "true", "timeout": 3601, **ASKER})

    assert response.status_code == 422


def _stops(pid: int, within: float = 2.0) -> bool:
    """Whether `pid` stops running within `within` seconds; a SIGKILL lands when the CPU gets to
    it."""
    deadline = time.monotonic() + within
    while _running(pid):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.02)
    return True


def _running(pid: int) -> bool:
    """Whether `pid` still runs. A killed process whose parent is gone stays a zombie until the
    machine's first process reaps it, which can take seconds, and a zombie still answers signal 0:
    on Linux its state says so."""
    stat = Path(f"/proc/{pid}/stat")
    if Path("/proc/self").exists():
        try:
            return stat.read_text().rsplit(")", 1)[1].split()[0] != "Z"
        except FileNotFoundError:
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True
