"""Moving in: the first time the engine meets its cloud computer on this release it sends the
move list (each task with its folder's name in `~/earlier/`, each Project with its name), once,
and keeps the skills found in the moved Project folders as the user's own; a cloud computer on the
release before, which has no move-in, isn't sent it again until it next wakes."""

import base64
from contextlib import closing

from atlas import paths
from atlas.integrations.machine_broker import Waking
from atlas.store.db import connect
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

PILOT_NOTES = "---\nname: pilot-notes\ndescription: Notes for the pilot\n---\nWrite notes.\n"


def _chat(fake_openai: FakeOpenAI, rpc: Rpc, ask: str, *, writes: bool) -> str:
    if writes:
        fake_openai.reply(ToolCall("WriteFile", {"path": "leads.csv", "content": "Acme"}))
    fake_openai.reply("Done.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, ask)
    return session


def _projects_before_they_were_dropped() -> None:
    """Projects as the release before left them: two routines sharing only the Nightly Project,
    and one with two Projects."""
    with closing(connect()) as database:
        database.executemany(
            "INSERT INTO projects (id, name, created_at) VALUES (?, ?, ?)",
            [("p-acme", "Acme pilot", 1.0), ("p-nightly", "Nightly", 2.0)],
        )
        database.executemany(
            "INSERT INTO routines (id, name, instruction, schedule, timezone, created_at)"
            " VALUES (?, ?, 'Run it', '0 9 * * 5', 'UTC', 1.0)",
            [("r-nightly", "Nightly leads"), ("r-morning", "Morning leads"), ("r-both", "Both")],
        )
        database.executemany(
            "INSERT INTO routine_projects (routine_id, project_id) VALUES (?, ?)",
            [
                ("r-nightly", "p-nightly"),
                ("r-morning", "p-nightly"),
                ("r-both", "p-acme"),
                ("r-both", "p-nightly"),
            ],
        )
        database.commit()


def _move_lists(fake_cloud_computer: FakeCloudComputer) -> list[dict[str, list[dict[str, str]]]]:
    return [r.body for r in fake_cloud_computer.requests if r.path == "/home/move-in"]


def test_the_engine_sends_the_move_list_once_and_keeps_the_moved_skills(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    _chat(fake_openai, rpc, "Build a lead list", writes=False)
    _projects_before_they_were_dropped()
    paths.old_project_skills_dir().mkdir(parents=True)
    fake_cloud_computer.moved_skills = [
        {"files": {"SKILL.md": base64.b64encode(PILOT_NOTES.encode()).decode()}}
    ]

    _chat(fake_openai, rpc, "Build a lead list", writes=True)
    _chat(fake_openai, rpc, "Refresh the list", writes=True)

    [moves] = _move_lists(fake_cloud_computer)
    assert [task["name"] for task in moves["tasks"]] == [
        "Build a lead list",
        "Build a lead list (1)",
    ]
    assert moves["projects"] == [
        {"id": "p-acme", "name": "Acme pilot"},
        {"id": "p-nightly", "name": "Nightly"},
    ]
    with closing(connect()) as database:
        folders = dict(database.execute("SELECT routine_id, folder FROM routine_folders"))
    assert folders == {"r-nightly": "Nightly", "r-morning": "Nightly"}
    move = fake_cloud_computer.requests.index(
        next(r for r in fake_cloud_computer.requests if r.path == "/home/move-in")
    )
    first_write = fake_cloud_computer.requests.index(
        next(r for r in fake_cloud_computer.requests if r.path == "/files/write")
    )
    assert move < first_write
    assert (paths.skills_dir() / "pilot-notes" / "SKILL.md").read_text() == PILOT_NOTES
    assert not paths.old_project_skills_dir().exists()


def test_a_move_list_not_acknowledged_is_sent_again_on_the_next_ask(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.refuse_next("/home/move-in", 503, "The cloud computer is starting.")

    _chat(fake_openai, rpc, "Build a lead list", writes=True)
    _chat(fake_openai, rpc, "Refresh the list", writes=True)
    _chat(fake_openai, rpc, "Add Globex", writes=True)

    assert len(_move_lists(fake_cloud_computer)) == 2
    assert [r.path for r in fake_cloud_computer.requests].count("/files/write") == 3


def test_a_cloud_computer_on_the_older_release_is_not_sent_the_list_again_while_awake(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    # The release before the home folder has no such route.
    fake_cloud_computer.refuse_next("/home/move-in", 404, "Not Found")

    _chat(fake_openai, rpc, "Build a lead list", writes=True)
    _chat(fake_openai, rpc, "Refresh the list", writes=True)

    assert len(_move_lists(fake_cloud_computer)) == 1
    assert [r.path for r in fake_cloud_computer.requests].count("/files/write") == 2


def test_a_cloud_computer_on_the_older_release_is_sent_the_list_again_once_it_wakes(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.refuse_next("/home/move-in", 404, "Not Found")
    _chat(fake_openai, rpc, "Build a lead list", writes=True)

    # It slept, and wakes on the new release for the next ask, which its own wake counts; the
    # ask after it is sent the list before it works.
    fake_cloud_computer.now += 3600
    fake_cloud_computer.broker.answers(Waking("starting"))
    _chat(fake_openai, rpc, "Refresh the list", writes=True)
    _chat(fake_openai, rpc, "Add Globex", writes=True)

    assert len(_move_lists(fake_cloud_computer)) == 2
    move = [r.path for r in fake_cloud_computer.requests].index("/home/move-in", 3)
    third_write = [
        i for i, r in enumerate(fake_cloud_computer.requests) if r.path == "/files/write"
    ][2]
    assert move < third_write
