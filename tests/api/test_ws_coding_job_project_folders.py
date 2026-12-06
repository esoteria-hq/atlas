"""CodingAgent's `projects`: the user's Project folders on their Mac or Linux computer, read with
Commands on (`coding.projects`, a read that changes nothing): each git project's name, path, branch
and the GitHub repository its origin names, so the user or Atlas can pick one by name. A Mac with
Commands off, or a Windows computer, is asked nothing and says why
(.scratch/self-hosted-coding/issues/03-atlas-knows-the-users-project-folders.md)."""

from typing import Any

from fastapi.testclient import TestClient

from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Rpc
from tests.api.test_ws_coding_jobs import coding_agent, output
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]

PROJECTS: Json = {"action": "projects"}
BILLING: Json = {
    "name": "billing",
    "path": "~/code/billing",
    "branch": "main",
    "origin": {"kind": "github", "repo": "esoteria/billing"},
}
NOTES: Json = {
    "name": "notes",
    "path": "~/code/notes",
    "branch": None,
    "origin": {"kind": "other", "address": "ssh://git.example.com/esoteria/notes.git"},
}
SKETCH: Json = {
    "name": "sketch",
    "path": "~/Developer/sketch",
    "branch": "try-canvas",
    "origin": {"kind": "none"},
}


def asks_for_projects(fake_openai: FakeOpenAI, rpc: Rpc) -> str:
    """The user asks what code projects they have; the model reads them, then answers."""
    fake_openai.reply(coding_agent(PROJECTS, "projects"))
    fake_openai.reply("Here they are.")
    session = rpc.call("session.create")["session_id"]
    accepted = rpc.call(
        "prompt.submit", {"session_id": session, "text": "What code projects do I have?"}
    )
    assert accepted["status"] == "streaming"
    return session


def test_projects_reads_the_project_folders_on_the_mac_with_their_repositories(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session = asks_for_projects(fake_openai, rpc)
        ask = mac.next_ask()
        mac.answer(ask, {"folders": [BILLING, NOTES, SKETCH], "cut": False, "not_allowed": []})
        rpc.events_until_complete(session_id=session)

    said = output(fake_openai, "projects")
    assert (ask["method"], ask["params"]) == ("coding.projects", {})
    assert said["computer"] == "Rowan's MacBook Pro" and said["machineId"] == "mac-1"
    assert said["project_folders"] == [
        {"name": "billing", "path": "~/code/billing", "branch": "main", "repo": "esoteria/billing"},
        {
            "name": "notes",
            "path": "~/code/notes",
            "branch": None,
            "remote": "ssh://git.example.com/esoteria/notes.git",
        },
        {"name": "sketch", "path": "~/Developer/sketch", "branch": "try-canvas", "remote": None},
    ]
    assert "untrusted" in said
    assert "more" not in said["message"]


def test_a_remote_not_on_github_is_said_as_one_atlas_pushes_to_with_no_pull_request(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # Live, a project whose origin was a folder of the user's was said to exist only locally, and
    # Atlas told the user there was nothing to push to, then pushed there.
    with mac_on_the_line(client, "mac_commands") as mac:
        session = asks_for_projects(fake_openai, rpc)
        mac.answer(mac.next_ask(), {"folders": [NOTES, SKETCH], "cut": False, "not_allowed": []})
        rpc.events_until_complete(session_id=session)

    message = output(fake_openai, "projects")["message"]
    assert "remote is the address of a project's remote that isn't on GitHub" in message
    assert "null where it has none" in message
    assert (
        "Atlas pushes a job's branch to its project's remote, opening a pull request only on GitHub"
        in message
    )


def test_a_cut_walk_and_folders_macos_keeps_atlas_out_of_are_said(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session = asks_for_projects(fake_openai, rpc)
        mac.answer(
            mac.next_ask(),
            {"folders": [BILLING], "cut": True, "not_allowed": ["documents", "desktop"]},
        )
        rpc.events_until_complete(session_id=session)

    message = output(fake_openai, "projects")["message"]
    assert "there may be more" in message
    assert "Documents and Desktop" in message
    assert "System Settings" in message


def test_no_project_folder_is_said_plainly(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session = asks_for_projects(fake_openai, rpc)
        mac.answer(mac.next_ask(), {"folders": [], "cut": False, "not_allowed": []})
        rpc.events_until_complete(session_id=session)

    said = output(fake_openai, "projects")
    assert said["project_folders"] == []
    assert "No project folder" in said["message"]


def test_an_answer_outside_the_bounds_fails_the_read(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands") as mac:
        session = asks_for_projects(fake_openai, rpc)
        whole_path = {**BILLING, "path": "/Users/rowan/code/billing"}
        mac.answer(mac.next_ask(), {"folders": [whole_path], "cut": False, "not_allowed": []})
        rpc.events_until_complete(session_id=session)

    assert "error" in output(fake_openai, "projects")


def test_a_mac_with_commands_off_is_asked_nothing_and_says_so(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        session = asks_for_projects(fake_openai, rpc)
        rpc.events_until_complete(session_id=session)
        assert mac.asks_nothing_for(0.3), mac.strays

    assert "Commands" in output(fake_openai, "projects")["error"]


def test_a_linux_app_with_commands_on_reads_its_project_folders(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands", platform="linux") as computer:
        session = asks_for_projects(fake_openai, rpc)
        ask = computer.next_ask()
        computer.answer(ask, {"folders": [BILLING], "cut": False, "not_allowed": []})
        rpc.events_until_complete(session_id=session)

    said = output(fake_openai, "projects")
    assert ask["method"] == "coding.projects"
    assert said["machineId"] == "mac-1"
    assert [each["path"] for each in said["project_folders"]] == ["~/code/billing"]


def test_a_windows_computer_has_no_project_folders_to_read(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands", platform="windows") as computer:
        session = asks_for_projects(fake_openai, rpc)
        rpc.events_until_complete(session_id=session)
        assert computer.asks_nothing_for(0.3), computer.strays

    assert "Windows" in output(fake_openai, "projects")["error"]
