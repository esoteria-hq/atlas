"""On the cloud computer the terminal is its own user: commands go to `terminal-runner` over its
socket, and run, time out and stop the same way."""

import asyncio
import json
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.keys import hash_of
from cloud_computer.terminal import LocalTerminal, RunnerTerminal
from tests.conftest import ASKER, KEY


@pytest.fixture
def runner(tmp_path: Path) -> Iterator[Path]:
    # A Unix socket's path must be short; the test's own folder can be too long on a Mac.
    socket = Path(tempfile.mkdtemp(dir="/tmp")) / "terminal.sock"
    work = tmp_path / "work"
    work.mkdir()
    process = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "from cloud_computer.cli import main; main()",
            "terminal-runner",
            "--socket",
            str(socket),
            "--work",
            str(work),
        ],
        cwd=Path(__file__).parent.parent,
    )
    try:
        deadline = time.monotonic() + 10
        while not socket.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        yield socket
    finally:
        process.terminate()
        process.wait(timeout=10)


@pytest.fixture
def runner_service(runner: Path, tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(
        data_dir=tmp_path, key_hash=hash_of(KEY), headless=True, terminal_socket=runner
    )
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as client:
        yield client


def test_a_command_runs_in_the_terminal_runner(runner_service: TestClient, tmp_path: Path) -> None:
    ran = runner_service.post(
        "/terminal/run",
        json={"command": "pwd; exit 4", "timeout": 10, "session_id": "s1", "trigger": "chat"},
    ).json()

    assert ran["exit_code"] == 4
    assert ran["output"] == f"{(tmp_path / 'work').resolve()}\n"


def test_the_secrets_a_command_carries_reach_it_in_the_terminal_runner(
    runner_service: TestClient,
) -> None:
    ran = runner_service.post(
        "/terminal/run",
        json={
            "command": 'printf "%s|%s" "$APIFY_TOKEN" "$ATLAS_SECRET_NAMES"',
            "timeout": 10,
            "session_id": "s1",
            "trigger": "chat",
            "secrets": {"APIFY_TOKEN": "apify_api_value_123"},
        },
    ).json()

    assert ran["output"] == "apify_api_value_123|APIFY_TOKEN", ran


def test_a_command_naming_its_task_folder_starts_there_in_the_terminal_runner(
    runner_service: TestClient, tmp_path: Path
) -> None:
    asker = {"session_id": "s1", "trigger": "job", "task_id": "t1", "folder": "routines/Nightly"}

    ran = runner_service.post(
        "/terminal/run", json={"command": 'pwd; echo "$HOME"', "timeout": 10, **asker}
    ).json()

    home = (tmp_path / "home").resolve()
    assert ran["output"] == f"{home}/routines/Nightly\n{home}\n", ran


def test_stop_reaches_the_terminal_runner(runner_service: TestClient) -> None:
    answers: list[dict[str, object]] = []
    asker = {"session_id": "stopping", "trigger": "chat"}

    def long_command() -> None:
        answers.append(
            runner_service.post(
                "/terminal/run", json={"command": "sleep 300", "timeout": 60, **asker}
            ).json()
        )

    running = threading.Thread(target=long_command)
    running.start()
    time.sleep(0.5)
    runner_service.post("/terminal/stop", json=asker)
    running.join(timeout=5)

    assert answers[0]["stopped"] is True


def test_the_terminal_runner_says_which_tasks_have_a_command_running(
    runner_service: TestClient, runner: Path
) -> None:
    owner = {"session_id": "busy", "trigger": "chat", "task_id": "busy-task"}
    started = runner_service.post(
        "/terminal/start",
        json={**owner, "command_id": "long", "command": "sleep 60", "timeout": 90},
    )
    assert started.status_code == 200, started.text
    terminal = RunnerTerminal(runner)
    try:
        assert asyncio.run(terminal.task_active("busy-task")) is True
        assert asyncio.run(terminal.task_active("other-task")) is False
    finally:
        runner_service.post("/terminal/stop", json=owner)


def test_forget_purges_terminal_private_files_without_following_links(tmp_path: Path) -> None:
    terminal = LocalTerminal(tmp_path / "work")
    work = terminal.folder("deleted", "work")
    cache = work / ".cache"
    cache.mkdir(mode=0o700)
    (cache / "native-state").write_text("private")
    sibling = terminal.folder("kept", "work")
    (sibling / "report.txt").write_text("keep")
    (work / "other-task").symlink_to(sibling, target_is_directory=True)

    asyncio.run(terminal.forget("session", "deleted"))

    assert not work.exists()
    assert (sibling / "report.txt").read_text() == "keep"


def test_a_command_in_the_terminal_runner_keeps_the_reps_clock(runner_service: TestClient) -> None:
    ran = runner_service.post(
        "/terminal/run",
        json={"command": 'echo "TZ=$TZ"; date +%z', "timeout": 10, **ASKER},
        headers={"Atlas-Rep-Timezone": "Asia/Tokyo"},
    ).json()

    assert ran["output"] == "TZ=Asia/Tokyo\n+0900\n"


def test_the_terminal_runner_takes_only_a_zone_this_machine_has(runner: Path) -> None:
    async def run_on(timezone: str) -> str:
        reader, writer = await asyncio.open_unix_connection(runner)
        request = {
            "op": "run",
            "session_id": "s1",
            "command": 'echo "TZ=$TZ"',
            "time_limit": 10,
            "timezone": timezone,
        }
        writer.write(json.dumps(request).encode() + b"\n")
        await writer.drain()
        answer = json.loads(await reader.readline())
        writer.close()
        return str(answer["output"])

    assert asyncio.run(run_on("Asia/Tokyo\nLD_PRELOAD=/work/x.so")) == "TZ=\n"
    assert asyncio.run(run_on("Asia/Tokyo")) == "TZ=Asia/Tokyo\n"


def _asked_of(runner: Path, **request: object) -> dict[str, object]:
    async def ask() -> dict[str, object]:
        reader, writer = await asyncio.open_unix_connection(runner)
        writer.write(json.dumps(request).encode() + b"\n")
        await writer.drain()
        answer = json.loads(await reader.readline())
        writer.close()
        return answer

    return asyncio.run(ask())


@pytest.mark.parametrize(
    "unchecked",
    [
        {"folder": "../../etc"},
        {"secrets": {"LD_PRELOAD": "/home/tester/planted.so"}},
        {
            "proxy_credentials": [
                {"name": "TOKEN", "host": "api.github.com", "secret_value": "bad\r\nheader"}
            ]
        },
        {"egress_allowlist": ["*"]},
    ],
)
def test_the_terminal_runner_checks_a_commands_folder_and_secrets_again(
    runner: Path, unchecked: dict[str, object]
) -> None:
    command = {"op": "run", "session_id": "s1", "command": "echo ran", "time_limit": 10}

    answer = _asked_of(runner, **command, **unchecked)

    assert "error" in answer, answer
    assert answer.get("output") is None, answer


def test_runner_terminal_preserves_no_such_file_for_receipts_command(
    runner: Path, tmp_path: Path
) -> None:
    from cloud_computer.coding_receipts import Receipts
    from cloud_computer.contracts import CommandStatusRequest
    from cloud_computer.files import NoSuchFile
    from cloud_computer.workspaces import Workspaces

    terminal = RunnerTerminal(runner)

    async def scenario() -> None:
        with pytest.raises(NoSuchFile):
            await terminal.status(
                CommandStatusRequest(
                    session_id="chat-1",
                    trigger="chat",
                    task_id="task-1",
                    command_id="missing-cmd",
                )
            )

        async def _failed(_held: object) -> None:
            return None

        receipts = Receipts(terminal, Workspaces(tmp_path / "home"), tmp_path / "jobs", _failed)
        record = {"session_id": "chat-1", "trigger": "chat", "task_id": "task-1"}
        assert await receipts.command(record, "missing-cmd") is None

    asyncio.run(scenario())


def test_proxy_credentials_and_egress_allowlist_run_through_terminal_runner(
    runner_service: TestClient,
) -> None:
    secret = "ghp_runner_isolated_secret_value_123"
    ran = runner_service.post(
        "/terminal/run",
        json={
            "command": 'printf "%s|%s" "$GITHUB_TOKEN" "$ATLAS_CREDENTIAL_PROXY"',
            "timeout": 10,
            "session_id": "s1",
            "trigger": "chat",
            "egress_allowlist": ["api.github.com"],
            "proxy_credentials": [
                {"name": "GITHUB_TOKEN", "host": "api.github.com", "secret_value": secret}
            ],
        },
    ).json()

    token, cred_url = str(ran["output"]).split("|")
    assert token.startswith("atlas_proxy_")
    assert secret not in str(ran["output"])
    assert cred_url.startswith("http://127.0.0.1:") and cred_url.endswith("/cred")
