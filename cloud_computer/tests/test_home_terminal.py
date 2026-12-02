"""A command of a task that names its task folder starts there, with `HOME` the home folder every
task shares, so it reads and changes another task's files; and every command of every task, a
routine's and a Subagent's too, is signed in to the user's CLI logins. Spec:
`.scratch/home-folder/spec.md` (Terminal)."""

import time
from pathlib import Path

from fastapi.testclient import TestClient

from tests.conftest import service_on

MONDAY = {"session_id": "monday", "trigger": "chat", "task_id": "monday-task"}
TUESDAY = {"session_id": "tuesday", "trigger": "chat", "task_id": "tuesday-task"}


def _run(service: TestClient, asker: dict[str, str], command: str) -> dict[str, object]:
    ran = service.post("/terminal/run", json={"command": command, "timeout": 30, **asker})
    assert ran.status_code == 200, ran.text
    return ran.json()


def test_a_command_starts_in_its_task_folder_and_changes_another_chats_file(
    service: TestClient, data_dir: Path
) -> None:
    monday = {**MONDAY, "folder": "chats/Lead list"}
    tuesday = {**TUESDAY, "folder": "chats/Update the list"}
    service.post("/files/write", json={**monday, "path": "leads.csv", "content": "Acme\n"})

    ran = _run(
        service,
        tuesday,
        'pwd; echo "$HOME"; echo Globex >> ~/chats/"Lead list"/leads.csv',
    )

    home = (data_dir / "home").resolve()
    assert ran["exit_code"] == 0, ran
    assert str(ran["output"]).splitlines() == [f"{home}/chats/Update the list", str(home)]
    read = service.post("/files/lines", json={**monday, "path": "leads.csv"})
    assert read.json()["lines"] == ["Acme", "Globex"]


def test_a_routines_and_a_subagents_commands_are_signed_in_to_the_cli_logins(
    tmp_path: Path,
) -> None:
    chat = {**MONDAY, "folder": "chats/Set up gh"}
    routine = {"session_id": "nightly", "trigger": "job", "task_id": "nightly-task"}
    subagent = {"session_id": "helper", "trigger": "event", "task_id": "helper-task"}
    with service_on(tmp_path) as service:
        saved = service.post(
            "/terminal/run",
            json={"command": "gh config set editor nano", "timeout": 30, **chat},
        ).json()
        assert saved["exit_code"] == 0, saved

        by_routine = _run(
            service, {**routine, "folder": "routines/Nightly"}, "gh config get editor"
        )
        started = service.post(
            "/terminal/start",
            json={
                "command": "gh config get editor",
                "timeout": 30,
                "command_id": "subagent-reads-gh",
                **subagent,
                "folder": "chats/Set up gh",
            },
        )
        assert started.status_code == 200, started.text
        by_subagent = _finished(service, "subagent-reads-gh", subagent)

    assert by_routine["output"] == "nano\n"
    assert by_subagent["output"] == "nano\n"


def _finished(service: TestClient, command_id: str, asker: dict[str, str]) -> dict[str, str]:
    deadline = time.monotonic() + 30
    while True:
        status = service.post("/terminal/status", json={"command_id": command_id, **asker}).json()
        if status["status"] != "running" or time.monotonic() > deadline:
            return status
        time.sleep(0.1)
