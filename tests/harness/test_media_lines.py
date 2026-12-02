"""The files a chat answer names on MEDIA: lines: whole lines outside code fences, each path in
the one spelling a published file records."""

from atlas.harness.media_lines import media_paths
from atlas.store.published_files import normal_path


def test_a_path_is_spelled_one_way_however_atlas_wrote_it() -> None:
    assert normal_path("work/report.pdf") == "work/report.pdf"
    assert normal_path("./work/report.pdf") == "work/report.pdf"
    assert normal_path("work//sub/report.pdf") == "work/sub/report.pdf"
    assert normal_path(" work/report.pdf ") == "work/report.pdf"
    task = "/data/tasks/" + "a" * 64
    assert normal_path(f"{task}/work/report.pdf") == "work/report.pdf"
    assert normal_path(f"{task}/downloads/q3.csv") == "downloads/q3.csv"
    assert normal_path("/work/sub/work/report.pdf") == "work/sub/work/report.pdf"


def test_media_lines_name_each_file_once_in_its_one_spelling() -> None:
    answer = "Ready.\n\nMEDIA:./work/a.pdf\nMEDIA:work/a.pdf\nMEDIA:/work/b.xlsx"

    assert media_paths(answer) == ["work/a.pdf", "work/b.xlsx"]


def test_a_media_line_inside_either_kind_of_code_fence_is_not_a_file() -> None:
    answer = "```\nMEDIA:work/a.pdf\n```\n~~~\nMEDIA:work/b.pdf\n~~~\nMEDIA:work/c.pdf"

    assert media_paths(answer) == ["work/c.pdf"]


def test_a_tilde_fence_stays_open_through_backticks() -> None:
    answer = "~~~\n```\nMEDIA:work/a.pdf\n~~~\nMEDIA:work/b.pdf"

    assert media_paths(answer) == ["work/b.pdf"]


def test_only_a_task_folders_own_full_path_is_rewritten() -> None:
    assert normal_path("/tmp/work/report.pdf") == "/tmp/work/report.pdf"
    assert normal_path("/home/rep/projects/a.txt") == "/home/rep/projects/a.txt"
    assert (
        normal_path("/data/tasks/not-a-digest/work/a.pdf") == "/data/tasks/not-a-digest/work/a.pdf"
    )


def test_another_tasks_file_is_never_named_for_this_one() -> None:
    mine, theirs = "a" * 64, "b" * 64
    answer = f"MEDIA:/data/tasks/{theirs}/work/a.pdf\nMEDIA:/data/tasks/{mine}/work/b.pdf"

    assert media_paths(answer, task_digest=mine) == ["work/b.pdf"]


def test_a_fence_closes_only_on_its_own_kind_at_least_as_long_with_nothing_after() -> None:
    assert media_paths("````\n```\nMEDIA:work/a.pdf\n````\nMEDIA:work/b.pdf") == ["work/b.pdf"]
    assert media_paths("```\n```python\nMEDIA:work/a.pdf\n```\nMEDIA:work/b.pdf") == ["work/b.pdf"]
    assert media_paths("~~~python\nMEDIA:work/a.pdf\n~~~\nMEDIA:work/b.pdf") == ["work/b.pdf"]


def test_a_file_on_the_reps_mac_is_never_taken_for_one_on_the_cloud_computer() -> None:
    answer = "Here.\n\nMEDIA:~/Work/Acme deck.pptx\nMEDIA:/Volumes/T7/old.pdf\nMEDIA:work/a.pdf"

    assert media_paths(answer) == ["work/a.pdf"]


def test_a_home_folder_path_is_spelled_from_the_tilde() -> None:
    assert normal_path("/data/home/chats/Acme/report.pdf") == "~/chats/Acme/report.pdf"
    assert normal_path("~/chats/Acme//report.pdf") == "~/chats/Acme/report.pdf"


def test_a_file_in_the_home_folders_own_folders_is_the_cloud_computers() -> None:
    answer = (
        "MEDIA:~/chats/Acme/report.pdf\nMEDIA:/data/home/uploads/deck.pdf\n"
        "MEDIA:~/routines/Morning/brief.md\nMEDIA:~/downloads/q3.csv\n"
        "MEDIA:~/earlier/Old chat/a.txt\nMEDIA:~/Downloads/mine.pdf\nMEDIA:~/Work/deck.pptx"
    )

    assert media_paths(answer) == [
        "~/chats/Acme/report.pdf",
        "~/uploads/deck.pdf",
        "~/routines/Morning/brief.md",
        "~/downloads/q3.csv",
        "~/earlier/Old chat/a.txt",
    ]


def test_a_coding_jobs_file_on_the_cloud_computer_is_the_cloud_computers() -> None:
    # A cloud job's chart, in its folder there; a Mac job's folder is `~/Atlas/coding-jobs/`.
    answer = (
        "MEDIA:~/coding-jobs/job-1a/atlas-artifacts/chart.png\n"
        "MEDIA:~/Atlas/coding-jobs/job-2b/repo/atlas-artifacts/shot.png"
    )

    assert media_paths(answer) == ["~/coding-jobs/job-1a/atlas-artifacts/chart.png"]


def test_a_path_in_the_task_folder_is_named_from_the_tilde() -> None:
    answer = "MEDIA:report.pdf\nMEDIA:~/chats/Acme/report.pdf\nMEDIA:~/uploads/deck.pdf"

    assert media_paths(answer, folder="chats/Acme") == [
        "~/chats/Acme/report.pdf",
        "~/uploads/deck.pdf",
    ]


def test_a_background_tasks_home_root_file_is_cloud_but_mac_documents_stay_mac() -> None:
    assert media_paths("MEDIA:~/report.csv", folder="~") == ["~/report.csv"]
    answer = (
        "MEDIA:~/report.csv\nMEDIA:/data/home/report.csv\nMEDIA:report.csv\n"
        "MEDIA:~/Documents/report.csv\nMEDIA:/Volumes/T7/report.csv"
    )

    assert media_paths(answer, folder="~") == ["~/report.csv"]
    assert media_paths("MEDIA:~/report.csv") == []


def test_a_moved_projects_folder_is_the_cloud_computers_by_the_folder_name_it_was_given() -> None:
    # A Project named `Q3 (2)` kept its name; one named Downloads moved to `~/Downloads (1)`,
    # so the Mac's own ~/Downloads stays the Mac's.
    moved = {"Q3 (2)", "Downloads (1)"}
    answer = (
        "MEDIA:~/Q3 (2)/plan.pdf\nMEDIA:~/Q3/other.pdf\nMEDIA:~/Downloads (1)/a.pdf\n"
        "MEDIA:~/Downloads/report.pdf"
    )

    assert media_paths(answer, moved_folders=moved) == [
        "~/Q3 (2)/plan.pdf",
        "~/Downloads (1)/a.pdf",
    ]
    assert media_paths(answer) == []
