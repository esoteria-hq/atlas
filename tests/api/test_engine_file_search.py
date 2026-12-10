"""The engine's own Device answers files.search (names, and words inside the files) and
files.list for chat, from the folders on the computer it runs on, never where keys are kept and
within its bounds."""

import io
import os
from pathlib import Path
from typing import Any

import docx
import pytest

from atlas import paths
from atlas.api import engine_file_search
from atlas.api.engine_files import EngineFiles
from atlas.devices.devices import Refused

pytestmark = pytest.mark.anyio

type Json = dict[str, Any]

T = 1_791_558_000.0


@pytest.fixture
def home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    for folder in ("Desktop", "Documents", "Downloads"):
        (home / folder).mkdir(parents=True)
    return home


@pytest.fixture(params=["linux", "win32"])
def files(home: Path, request: pytest.FixtureRequest) -> EngineFiles:
    return EngineFiles(request.param, home, name="Framework")


def put(home: Path, path: str, data: bytes | str = b"hello", *, changed: float = T) -> Path:
    file = home / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(data.encode() if isinstance(data, str) else data)
    os.utime(file, (changed, changed))
    return file


def word_file(text: str) -> bytes:
    document = docx.Document()
    document.add_paragraph(text)
    saved = io.BytesIO()
    document.save(saved)
    return saved.getvalue()


async def search(files: EngineFiles, **asked: Any) -> Json:
    params = {
        "words": None,
        "name": None,
        "kind": None,
        "folder": None,
        "changed_after": None,
        "changed_before": None,
        "limit": 20,
        **asked,
    }
    return await files.ask("files.search", params)


def found(answer: Json) -> list[str]:
    return [file["path"] for file in answer["files"]]


async def test_a_search_by_name_finds_files_and_folders_newest_first(
    files: EngineFiles, home: Path
) -> None:
    put(home, "Documents/Acme/Acme MSA.pdf", changed=T)
    put(home, "Desktop/acme notes.md", changed=T + 60)
    put(home, "Downloads/Globex.pdf")
    os.utime(home / "Documents/Acme", (T - 60, T - 60))

    answer = await search(files, name="acme")

    assert found(answer) == [
        "~/Desktop/acme notes.md",
        "~/Documents/Acme/Acme MSA.pdf",
        "~/Documents/Acme",
    ]
    assert answer["files"][1]["kind"] == "pdf"
    assert answer["files"][2]["kind"] == "folder"
    assert answer["more"] is False
    assert answer["walked"] is False


async def test_a_search_by_words_finds_them_inside_text_and_word_files(
    files: EngineFiles, home: Path
) -> None:
    put(home, "Documents/call.md", "Called Dana Whitfield, VP Ops at Northwind.", changed=T)
    put(home, "Documents/brief.docx", word_file("Résumé: Priya Raman runs procurement."))
    put(home, "Documents/other.md", "Nothing about anyone.")

    assert found(await search(files, words="whitfield northwind")) == ["~/Documents/call.md"]
    assert found(await search(files, words="resume priya")) == ["~/Documents/brief.docx"]
    assert found(await search(files, words="nobody here")) == []


async def test_a_search_keeps_to_its_kind_folder_and_window(files: EngineFiles, home: Path) -> None:
    put(home, "Documents/q3 plan.md", changed=T)
    put(home, "Documents/q3 plan.pdf", changed=T)
    put(home, "Desktop/q3 plan old.md", changed=T - 86_400)

    assert found(await search(files, name="q3", kind="pdf")) == ["~/Documents/q3 plan.pdf"]
    assert found(await search(files, name="q3", folder="~/Desktop")) == ["~/Desktop/q3 plan old.md"]
    assert sorted(found(await search(files, name="q3", changed_after=T - 60))) == [
        "~/Documents/q3 plan.md",
        "~/Documents/q3 plan.pdf",
    ]


async def test_a_search_never_finds_where_keys_are_kept(files: EngineFiles, home: Path) -> None:
    put(home, ".ssh/id_rsa", "-----BEGIN OPENSSH PRIVATE KEY----- acme")
    put(home, "Documents/id_rsa", "acme")
    put(home, "Documents/acme.pem", "acme")
    put(home, "Documents/.env", "ACME_KEY=1")
    (home / "Documents/acme-keys").symlink_to(home / ".ssh")
    (home / "Documents/acme.txt").symlink_to(home / ".ssh/id_rsa")
    put(paths.atlas_home(), "acme.md", "acme")

    assert found(await search(files, words="acme")) == []
    assert found(await search(files, name="id_rsa")) == []
    with pytest.raises(Refused) as refused:
        await search(files, name="id_rsa", folder="~/.ssh")
    assert refused.value.code == "off_limits"


@pytest.mark.parametrize("place", [".ssh", ".password-store"])
async def test_a_place_off_limits_that_is_a_link_into_the_folders_is_never_found_or_listed(
    files: EngineFiles, home: Path, place: str
) -> None:
    put(home, "Documents/keys/acme bank.md", "acme sign-in")
    put(home, "Documents/acme.md", "acme")
    (home / place).symlink_to(home / "Documents/keys")

    assert found(await search(files, words="acme")) == ["~/Documents/acme.md"]
    assert found(await search(files, name="bank")) == []
    listing = await files.ask("files.list", {"path": "~/Documents", "hidden": True, "limit": 50})
    assert [entry["name"] for entry in listing["entries"]] == ["acme.md"]
    with pytest.raises(Refused) as refused:
        await files.ask("files.list", {"path": "~/Documents/keys", "hidden": True, "limit": 50})
    assert refused.value.code == "off_limits"


async def test_a_search_keeps_to_the_folders_switched_on(files: EngineFiles, home: Path) -> None:
    put(home, "acme.md")
    put(home, "Downloads/acme.pdf")
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text("files:\n  downloads: off\n")

    assert found(await search(files, name="acme")) == []
    assert found(await search(files, name="acme", folder="~")) == []


async def test_a_search_says_more_matched_past_its_walk(
    files: EngineFiles, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engine_file_search, "MOST_WALKED", 5)
    for n in range(10):
        put(home, f"Documents/acme {n}.md")

    answer = await search(files, name="acme")

    assert answer["more"] is True


async def test_a_search_says_when_it_left_words_inside_files_unread(
    files: EngineFiles, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engine_file_search, "MOST_READ_INSIDE", 2)
    for n in range(5):
        put(home, f"Documents/note {n}.md", "Northwind", changed=T + n)

    answer = await search(files, words="northwind")

    assert found(answer) == ["~/Documents/note 4.md", "~/Documents/note 3.md"]
    assert answer["walked"] is True


async def test_files_list_lists_a_folder_folders_first(files: EngineFiles, home: Path) -> None:
    put(home, "Documents/b.md", "bb", changed=T)
    put(home, "Documents/a.pdf", changed=T)
    put(home, "Documents/.hidden.md")
    put(home, "Documents/id_rsa")
    put(home, "Documents/Acme/x.md")
    (home / "Documents/ssh").symlink_to(home / ".ssh")
    put(home, ".ssh/config")

    answer = await files.ask("files.list", {"path": "~/Documents", "hidden": False, "limit": 2})

    assert answer["path"] == "~/Documents"
    assert [entry["name"] for entry in answer["entries"]] == ["Acme", "a.pdf"]
    assert answer["entries"][0]["folder"] is True
    assert answer["more"] == 1
    every = await files.ask("files.list", {"path": "~/Documents", "hidden": True, "limit": 50})
    assert [entry["name"] for entry in every["entries"]] == ["Acme", ".hidden.md", "a.pdf", "b.md"]


async def test_files_list_of_the_home_folder_names_the_folders_atlas_reads(
    files: EngineFiles,
) -> None:
    with pytest.raises(Refused) as refused:
        await files.ask("files.list", {"path": "~", "hidden": False, "limit": 50})

    assert refused.value.code == "bad_request"
    assert "~/Desktop, ~/Documents and ~/Downloads" in refused.value.message


async def test_files_list_never_lists_where_keys_are_kept(files: EngineFiles, home: Path) -> None:
    put(home, ".ssh/config")

    with pytest.raises(Refused) as refused:
        await files.ask("files.list", {"path": "~/.ssh", "hidden": True, "limit": 50})

    assert refused.value.code == "off_limits"


async def test_whole_disk_chat_lists_home_and_searches_home_plus_mounted(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mounted = tmp_path / "mounted_docs"
    mounted.mkdir()
    monkeypatch.setenv("ATLAS_DOCUMENTS", str(mounted))
    put(home, "work/roadmap.md", "Northwind Q4 roadmap", changed=T + 60)
    put(home, ".ssh/id_rsa", "Northwind secret")
    put(home, ".env", "NORTHWIND_KEY=1")
    put(mounted, "client/brief.md", "Northwind brief", changed=T)
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text("files:\n  whole_disk: true\n")
    files = EngineFiles("linux", home, name="Framework")

    listing = await files.ask(
        "files.list", {"path": "~", "hidden": True, "limit": 50, "whole_disk": True}
    )
    assert listing["path"] == "~"
    names = [entry["name"] for entry in listing["entries"]]
    assert "work" in names
    assert ".ssh" not in names
    assert ".env" not in names

    searched_none = await search(files, words="northwind", folder=None, whole_disk=True)
    assert found(searched_none) == ["~/work/roadmap.md", f"{mounted}/client/brief.md"]

    searched_tilde = await search(files, words="northwind", folder="~", whole_disk=True)
    assert found(searched_tilde) == ["~/work/roadmap.md", f"{mounted}/client/brief.md"]

    # Without whole_disk=True on the ask, ~/work is not found and ~ cannot be listed.
    assert found(await search(files, words="northwind", folder=None)) == [
        f"{mounted}/client/brief.md"
    ]
    with pytest.raises(Refused) as refused:
        await files.ask("files.list", {"path": "~", "hidden": False, "limit": 50})
    assert refused.value.code == "bad_request"
