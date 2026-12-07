"""Atlas's files on the cloud computer, for the engine's read_file, search_files, write_file and
patch: in the downloads and work folders only; a file is written over only once the session has
read it as it is now; edits replace text exactly, or line for line with the spaces at each line's
ends ignored."""

import base64
import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import ASKER

S2 = {"session_id": "s2", "trigger": "chat"}


def _post(service: TestClient, route: str, asker: dict[str, str] = ASKER, **body: Any) -> Any:
    return service.post(route, json={**asker, **body})


def test_a_text_files_lines_from_an_offset(service: TestClient, data_dir: Path) -> None:
    (data_dir / "work" / "leads.csv").write_text("name,title\nPriya,VP Sales\nRaj,CTO\n")

    read = _post(service, "/files/lines", path="work/leads.csv", offset=2, limit=1)

    assert read.json() == {
        "path": "work/leads.csv",
        "first": 2,
        "lines": ["Priya,VP Sales"],
        "total_lines": 3,
    }


def test_a_very_long_line_shows_its_start_and_how_much_more(
    service: TestClient, data_dir: Path
) -> None:
    (data_dir / "work" / "minified.json").write_text("x" * 2_500)

    (line,) = _post(service, "/files/lines", path="work/minified.json").json()["lines"]

    assert line == "x" * 2_000 + " … [500 more characters on this line]"


def test_a_file_that_isnt_text_is_refused_with_what_to_do(
    service: TestClient, data_dir: Path
) -> None:
    (data_dir / "downloads" / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00")

    refused = _post(service, "/files/lines", path="downloads/logo.png")

    assert refused.status_code == 400
    assert refused.json()["error"].startswith("downloads/logo.png isn't a text file Atlas can read")


@pytest.mark.parametrize(
    "path", ["/etc/hosts", "work/../browser-profile/Local State", "browser-profile/x"]
)
def test_nothing_outside_the_two_folders_is_read_or_written(service: TestClient, path: str) -> None:
    read = _post(service, "/files/lines", path=path)
    written = _post(service, "/files/write", path=path, content="x")

    for refused in (read, written):
        assert refused.status_code == 404
        assert refused.json() == {
            "error": f"{path} isn't in the cloud computer's work or downloads folder."
        }


def test_a_link_out_of_the_work_folder_is_refused(service: TestClient, data_dir: Path) -> None:
    (data_dir / "work" / "escape").symlink_to(data_dir / "browser-profile")

    refused = _post(service, "/files/write", path="work/escape/Cookies", content="x")

    assert refused.status_code == 404
    assert not (data_dir / "browser-profile" / "Cookies").exists()


def test_a_new_file_is_written_with_its_folders(service: TestClient, data_dir: Path) -> None:
    written = _post(service, "/files/write", path="work/reports/q3.md", content="# Q3\n")

    assert written.json() == {"path": "work/reports/q3.md", "bytes": 5, "created": True}
    assert (data_dir / "work" / "reports" / "q3.md").read_text() == "# Q3\n"


def test_a_file_is_written_over_only_once_this_session_read_it(
    service: TestClient, data_dir: Path
) -> None:
    (data_dir / "work" / "notes.md").write_text("old notes")

    blind = _post(service, "/files/write", path="work/notes.md", content="new")
    _post(service, "/files/lines", path="work/notes.md")
    other_session = _post(service, "/files/write", S2, path="work/notes.md", content="new")
    after_reading = _post(service, "/files/write", path="work/notes.md", content="new")

    assert blind.status_code == other_session.status_code == 409
    assert blind.json()["error"] == (
        "work/notes.md is already there, and Atlas never replaces a file it hasn't read all of as"
        " it is now: read it with Read first, or edit part of it with patch."
    )
    assert after_reading.json() == {"path": "work/notes.md", "bytes": 3, "created": False}


def test_a_file_that_changed_since_it_was_read_is_not_written_over(
    service: TestClient, data_dir: Path
) -> None:
    note = data_dir / "work" / "changing.md"
    note.write_text("first")
    _post(service, "/files/lines", path="work/changing.md")
    note.write_text("the terminal changed it")

    refused = _post(service, "/files/write", path="work/changing.md", content="mine")

    assert refused.status_code == 409
    assert note.read_text() == "the terminal changed it"


def test_patch_replaces_text_exactly_and_answers_the_diff(
    service: TestClient, data_dir: Path
) -> None:
    (data_dir / "work" / "pitch.md").write_text("Dear Priya,\nOur price is $40.\nThanks\n")

    patched = _post(
        service,
        "/files/patch",
        path="work/pitch.md",
        old_string="$40",
        new_string="$35",
    ).json()

    assert (
        data_dir / "work" / "pitch.md"
    ).read_text() == "Dear Priya,\nOur price is $35.\nThanks\n"
    assert patched["replaced"] == 1
    assert "-Our price is $40.\n+Our price is $35.\n" in patched["diff"]


def test_patch_finds_lines_whatever_the_spaces_at_their_ends(
    service: TestClient, data_dir: Path
) -> None:
    (data_dir / "work" / "script.py").write_text(
        "def main():\n    total = 0   \n    return total\n"
    )

    patched = _post(
        service,
        "/files/patch",
        path="work/script.py",
        old_string="total = 0\nreturn total",
        new_string="    total = 1\n    return total",
    )

    assert patched.status_code == 200
    assert (data_dir / "work" / "script.py").read_text() == (
        "def main():\n    total = 1\n    return total\n"
    )


def test_patch_refuses_text_that_is_there_twice_unless_asked_for_every_one(
    service: TestClient, data_dir: Path
) -> None:
    (data_dir / "work" / "twice.md").write_text("Acme\nGlobex\nAcme\n")

    twice = _post(service, "/files/patch", path="work/twice.md", old_string="Acme", new_string="X")
    every = _post(
        service,
        "/files/patch",
        path="work/twice.md",
        old_string="Acme",
        new_string="X",
        replace_all=True,
    )

    assert twice.status_code == 409
    assert twice.json()["error"] == (
        "old_string is in work/twice.md 2 times (lines 1, 3): give more of the text around it,"
        " or set replace_all."
    )
    assert every.json()["replaced"] == 2
    assert (data_dir / "work" / "twice.md").read_text() == "X\nGlobex\nX\n"


def test_patch_says_when_the_text_isnt_there(service: TestClient, data_dir: Path) -> None:
    (data_dir / "work" / "absent.md").write_text("Acme")

    missing = _post(
        service, "/files/patch", path="work/absent.md", old_string="Globex", new_string="X"
    )

    assert missing.status_code == 404
    assert missing.json() == {
        "error": "old_string isn't in work/absent.md: read it with Read and copy the text exactly."
    }


def test_a_file_read_then_patched_can_then_be_written_over(
    service: TestClient, data_dir: Path
) -> None:
    (data_dir / "work" / "draft.md").write_text("v1")
    _post(service, "/files/lines", path="work/draft.md")
    _post(service, "/files/patch", path="work/draft.md", old_string="v1", new_string="v2")

    written = _post(service, "/files/write", path="work/draft.md", content="v3")

    assert written.status_code == 200


def test_search_finds_a_pattern_in_contents_with_lines_around_it(
    service: TestClient, data_dir: Path
) -> None:
    folder = data_dir / "work" / "search-here"
    folder.mkdir()
    (folder / "team.txt").write_text("Our team\nPriya <priya@acme.com>\nRaj\n")
    (folder / "notes.txt").write_text("nothing here")

    found = _post(
        service,
        "/files/search",
        path="work/search-here",
        pattern=r"[\w.]+@acme\.COM",
        context=1,
    ).json()

    assert found["total"] == 1
    assert found["matches"] == [
        {
            "path": "work/search-here/team.txt",
            "line": 2,
            "lines": "1-Our team\n2:Priya <priya@acme.com>\n3-Raj",
        }
    ]
    assert found["counts"] == {"work/search-here/team.txt": 1}


def test_search_passes_by_installed_packages_and_hidden_folders(
    service: TestClient, data_dir: Path
) -> None:
    folder = data_dir / "work" / "project"
    for inside in ("node_modules/pkg", ".venv/lib", "src"):
        (folder / inside).mkdir(parents=True)
        (folder / inside / "a.txt").write_text("needle")

    found = _post(service, "/files/search", path="work/project", pattern="needle").json()

    assert found["files"] == ["work/project/src/a.txt"]


def test_search_finds_files_by_name(service: TestClient, data_dir: Path) -> None:
    folder = data_dir / "downloads" / "exports"
    folder.mkdir()
    for name in ("leads.csv", "Accounts.CSV", "report.pdf"):
        (folder / name).write_text("x")

    found = _post(
        service, "/files/search", path="downloads/exports", pattern="*.csv", target="files"
    ).json()

    assert found == {
        "total": 2,
        "matches": [],
        "files": ["downloads/exports/Accounts.CSV", "downloads/exports/leads.csv"],
        "counts": {},
        "capped": False,
    }


def test_a_pattern_that_isnt_one_is_refused(service: TestClient) -> None:
    refused = _post(service, "/files/search", path="work/", pattern="(")

    assert refused.status_code == 400
    assert refused.json()["error"].startswith("That pattern isn't a valid regular expression")


def test_a_file_read_only_in_part_is_not_written_over(service: TestClient, data_dir: Path) -> None:
    (data_dir / "work" / "long.md").write_text("".join(f"line {n}\n" for n in range(10)))
    _post(service, "/files/lines", path="work/long.md", limit=5)

    halfway = _post(service, "/files/write", path="work/long.md", content="new")
    _post(service, "/files/lines", path="work/long.md", offset=6)
    all_read = _post(service, "/files/write", path="work/long.md", content="new")

    assert halfway.status_code == 409
    assert all_read.status_code == 200


def test_a_patch_without_reading_doesnt_let_the_file_be_written_over(
    service: TestClient, data_dir: Path
) -> None:
    (data_dir / "work" / "unread.md").write_text("Acme\nGlobex\n")
    _post(service, "/files/patch", path="work/unread.md", old_string="Acme", new_string="X")

    refused = _post(service, "/files/write", path="work/unread.md", content="all new")

    assert refused.status_code == 409


def test_a_loose_patch_adds_no_blank_line_and_skips_overlaps(
    service: TestClient, data_dir: Path
) -> None:
    (data_dir / "work" / "loose.txt").write_text("x \nx \nx \nend\n")

    _post(
        service,
        "/files/patch",
        path="work/loose.txt",
        old_string="x\nx",
        new_string="y\n",
        replace_all=True,
    )

    assert (data_dir / "work" / "loose.txt").read_text() == "y\nx \nend\n"


def test_a_link_at_the_files_name_is_never_followed(service: TestClient, data_dir: Path) -> None:
    secret = data_dir / "browser-profile" / "Login Data"
    secret.parent.mkdir(exist_ok=True)
    secret.write_text("the rep's logins")
    (data_dir / "work" / "logins.txt").symlink_to(secret)

    read = _post(service, "/files/lines", path="work/logins.txt")
    written = _post(service, "/files/write", path="work/logins.txt", content="x")
    searched = _post(service, "/files/search", path="work/", pattern="logins").json()

    assert read.status_code == written.status_code == 404
    assert secret.read_text() == "the rep's logins"
    assert "work/logins.txt" not in searched["files"]


def test_a_file_with_a_line_too_long_to_read_whole_is_never_written_over(
    service: TestClient, data_dir: Path
) -> None:
    (data_dir / "work" / "wide.csv").write_text("x" * 2_500 + "\nend\n")
    _post(service, "/files/lines", path="work/wide.csv")

    refused = _post(service, "/files/write", path="work/wide.csv", content="new")

    assert refused.status_code == 409
    assert refused.json()["error"] == (
        "work/wide.csv is already there, and has lines longer than Read shows, so Atlas"
        " can't have read all of it: edit it with patch, or replace it in the terminal."
    )


def test_a_pipe_is_refused_at_once_never_waited_on(service: TestClient, data_dir: Path) -> None:
    os.mkfifo(data_dir / "work" / "pipe")

    read = _post(service, "/files/lines", path="work/pipe")
    written = _post(service, "/files/write", path="work/pipe", content="x")
    searched = _post(service, "/files/search", path="work/", pattern="x").json()

    assert read.json() == {"error": "work/pipe isn't a regular file Atlas can read."}
    assert written.status_code == 409
    assert "work/pipe" not in searched["files"]


def test_a_search_never_walks_through_a_link(service: TestClient, data_dir: Path) -> None:
    (data_dir / "browser-profile" / "Default").mkdir(parents=True, exist_ok=True)
    (data_dir / "browser-profile" / "Default" / "Cookies").write_text("x")
    (data_dir / "work" / "profile-link").symlink_to(data_dir / "browser-profile")

    by_name = _post(
        service, "/files/search", path="work/profile-link/Default", pattern="*", target="files"
    )

    assert by_name.status_code == 404
    assert "Cookies" not in by_name.text


def test_a_long_file_name_is_written(service: TestClient, data_dir: Path) -> None:
    name = "n" * 250 + ".md"

    written = _post(service, "/files/write", path=f"work/{name}", content="x")

    assert written.status_code == 200
    assert (data_dir / "work" / name).read_text() == "x"


def test_a_name_too_long_for_the_disk_is_refused_in_words(service: TestClient) -> None:
    refused = _post(service, "/files/write", path="work/" + "n" * 300, content="x")

    assert refused.status_code == 400
    assert refused.json()["error"].endswith("couldn't be written: File name too long.")


def test_a_read_returns_only_lines_the_model_will_see_whole(
    service: TestClient, data_dir: Path
) -> None:
    (data_dir / "work" / "many.txt").write_text("".join("y" * 99 + "\n" for _ in range(3_000)))

    read = _post(service, "/files/lines", path="work/many.txt").json()

    shown = "\n".join(f"{n}|{line}" for n, line in enumerate(read["lines"], start=1))
    assert len(shown) + 1 <= 100_000
    assert len(read["lines"]) < 3_000


def _upload(service: TestClient, path: str, data: bytes, offset: int, end: bool) -> Any:
    content = base64.b64encode(data).decode()
    return _post(
        service, "/files/upload", path=path, content_base64=content, offset=offset, end=end
    )


def test_a_file_from_elsewhere_arrives_a_chunk_at_a_time_and_appears_only_whole(
    service: TestClient, data_dir: Path
) -> None:
    first = _upload(service, "work/mac/Acme deck.pptx", b"\x00\x01deck", 0, False)
    assert not (data_dir / "work" / "mac" / "Acme deck.pptx").exists()
    last = _upload(service, "work/mac/Acme deck.pptx", b" pages\xff", 6, True)

    assert first.json() == {"path": "work/mac/Acme deck.pptx", "bytes": 6, "done": False}
    assert last.json() == {"path": "work/mac/Acme deck.pptx", "bytes": 13, "done": True}
    assert (data_dir / "work" / "mac" / "Acme deck.pptx").read_bytes() == b"\x00\x01deck pages\xff"
    assert sorted(os.listdir(data_dir / "work" / "mac")) == ["Acme deck.pptx"]


def test_an_upload_never_replaces_a_file_already_there(service: TestClient, data_dir: Path) -> None:
    (data_dir / "work" / "deck.pptx").write_bytes(b"mine")

    refused = _upload(service, "work/deck.pptx", b"theirs", 0, True)

    assert refused.status_code == 409
    assert refused.json() == {
        "error": "work/deck.pptx is already there: upload it under another name.",
        "name": "taken",
    }, "an engine on 0.1.10 reads the words, a newer one the mark"
    assert (data_dir / "work" / "deck.pptx").read_bytes() == b"mine"


def test_an_upload_chunk_out_of_order_is_refused(service: TestClient, data_dir: Path) -> None:
    _upload(service, "work/a.pdf", b"abc", 0, False)

    refused = _upload(service, "work/a.pdf", b"xyz", 9, True)

    assert refused.status_code == 409
    assert "went missing" in refused.json()["error"]
    assert "name" not in refused.json()
    assert not (data_dir / "work" / "a.pdf").exists()


@pytest.mark.parametrize("path", ["shared/a.pdf", "/etc/a.pdf", "work/../a.pdf", "work"])
def test_an_upload_goes_only_into_the_work_and_downloads_folders(
    service: TestClient, path: str
) -> None:
    assert _upload(service, path, b"x", 0, True).status_code in (400, 404)
