"""The "Where things are" section every run reading the main instructions is given: the map of
the server and, with a cloud computer, its home folder, and the line naming the task's own folder
there."""

from collections.abc import Collection
from datetime import UTC, datetime
from os.path import commonprefix
from zoneinfo import ZoneInfo

from atlas.config import has_cloud_computer
from atlas.harness.prompt import Surface, Trigger
from tests.api.cloud_computers import name_cloud_computer
from tests.harness.run_kinds import built, kind, own_tools

STARTED = datetime(2026, 10, 31, 9, 30, tzinfo=UTC)
HEADING = "# Where things are"
# The runs read here, as the API starts them (trigger, toolset, surface, type): a card's discussion
# reads the main instructions in a chat (the user's chat is told its folder in its <task> block,
# tests/harness/test_chat_v2_prompt.py) and first discovery in an event; a routine's run and a
# Wake-up read the chat's.
RUNS: dict[str, tuple[Trigger, str, Surface | None, str | None]] = {
    "discussion": ("job", "discussion", "chat", None),
    "first_discovery": ("event", "first_discovery", None, None),
    "routine_run": ("job", "routine", "routine", "routineRun"),
    "wake_up": ("event", "wake_up", None, None),
}


def prompt(
    run: str = "discussion",
    *,
    cloud_computer: bool = True,
    task_folder: str | None = "chats/Acme renewal",
    without: Collection[str] = (),
) -> str:
    """`run`'s prompt with every tool its kind has on a profile with a cloud computer (or none),
    less `without`."""
    if cloud_computer and not has_cloud_computer():
        name_cloud_computer()
    trigger, toolset, surface, subagent_type = RUNS[run]
    return built(
        toolset,
        subagent_type,
        trigger=trigger,
        surface=surface,
        pinned=own_tools(kind(toolset, subagent_type)) - set(without) if without else None,
        started_at=STARTED,
        zone=ZoneInfo("Europe/Berlin"),
        cloud_computer=cloud_computer,
        task_folder=task_folder,
    )


def test_a_chat_in_a_task_folder_is_told_the_map_beside_the_routes() -> None:
    text = prompt()

    after_routes = text.index("# Finding things and getting them done")
    where = text.index(HEADING)
    assert after_routes < where < text.index("# People, companies and documents")
    section = text[where : text.index("\n\n#", where)]
    for said in (
        "Rolodex",
        "Notepad",
        "skills",
        "every chat, routine and Subagent",
        "~/uploads/",
        "~/downloads/",
        "~/earlier/",
        "/tmp",
        "SearchPublishedFiles",
    ):
        assert said in section
    assert "/data/" not in section


def test_the_prompt_names_this_tasks_own_folder() -> None:
    assert "~/chats/Acme renewal/" in prompt()
    assert "~/routines/Morning pipeline/" in prompt(
        "routine_run", task_folder="routines/Morning pipeline"
    )


def test_a_chat_with_no_folder_yet_is_told_where_it_will_be() -> None:
    told = prompt(task_folder=None).split("\n\n")[-2]

    assert "~/chats/" in told
    assert "named after this chat" in told


def test_two_chats_share_every_section_before_the_skills_whatever_their_folders() -> None:
    first, second = prompt(task_folder="chats/Acme"), prompt(task_folder="chats/Globex")

    assert first.index("# Skills") <= len(commonprefix([first, second]))


def test_a_job_or_event_works_at_the_top_of_the_home_folder() -> None:
    assert "This task works at the top of the home folder, ~/." in prompt(
        "first_discovery", task_folder="~"
    )
    # A Wake-up reads the chat's prompt, which names its folder where Shell starts.
    assert "Shell starts at the top of the home folder, ~/ in /data/home" in prompt(
        "wake_up", task_folder="~"
    )


def test_every_run_is_told_the_map_even_without_the_terminal() -> None:
    assert "~/uploads/" in prompt(without={"Shell"})


def test_without_a_cloud_computer_only_the_servers_half_is_told() -> None:
    text = prompt(cloud_computer=False, task_folder=None)
    section = text[text.index(HEADING) : text.index("\n\n#", text.index(HEADING))]

    assert "Rolodex" in section
    assert "~/" not in section
    assert "This task's folder" not in text


def test_no_section_names_the_old_task_folders() -> None:
    text = prompt()

    assert "work/" not in text
    assert "Work/downloads" not in text
