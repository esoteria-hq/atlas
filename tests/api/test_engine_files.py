"""The engine's own Device answers files.changed, files.scope and files.read from the folders on
the computer it runs on, as a Mac answers them (tests/api/fake_mac_files.py is that model), with
Filter 1 and the off-limits places applied."""

import base64
import hashlib
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from atlas import paths
from atlas.api import engine_file_reach, engine_files
from atlas.api.engine_files import EngineFiles
from atlas.devices.devices import Refused

pytestmark = pytest.mark.anyio

type Json = dict[str, Any]

LIMITS = {"most_bytes": 20 * 1024 * 1024, "most_pages": 250}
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


def config(text: str) -> None:
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text(text)


async def changed(files: EngineFiles, **window: Any) -> Json:
    params = {"since": None, "before": None, "cursor": None, **LIMITS, **window}
    return await files.ask("files.changed", params)


def listed(answer: Json) -> list[str]:
    return [file["path"] for file in answer["files"]]


async def test_files_changed_lists_the_documents_in_the_folders_newest_first(
    files: EngineFiles, home: Path
) -> None:
    put(home, "Documents/Acme notes.md", "Dana runs ops at Acme.", changed=T)
    put(home, "Desktop/Deck.pptx", b"deck", changed=T + 60)
    put(home, "Downloads/MSA.pdf", b"%PDF", changed=T - 60)

    answer = await changed(files)

    assert listed(answer) == [
        "~/Desktop/Deck.pptx",
        "~/Documents/Acme notes.md",
        "~/Downloads/MSA.pdf",
    ]
    notes = answer["files"][1]
    assert notes == {
        "path": "~/Documents/Acme notes.md",
        "size": len("Dana runs ops at Acme."),
        "changed": T,
        "pages": None,
        "fingerprint": hashlib.sha256(b"Dana runs ops at Acme.").hexdigest(),
    }
    assert answer["cursor"] is None


async def test_filter_1_leaves_out_hidden_code_and_other_kinds_of_files(
    files: EngineFiles, home: Path
) -> None:
    put(home, "Documents/plan.md")
    put(home, "Documents/.hidden.md")
    put(home, "Documents/.notes/kept.md")
    put(home, "Documents/~$Deck.pptx")
    put(home, "Documents/photo.png")
    put(home, "Documents/app/node_modules/readme.md")
    put(home, "Documents/repo/.git/HEAD", b"ref")
    put(home, "Documents/repo/README.md")
    put(home, "Documents/Tools.app/info.txt")
    put(home, "Documents/big.pdf", b"x" * 2048)

    answer = await changed(files, most_bytes=1024)

    assert listed(answer) == ["~/Documents/plan.md"]


async def test_files_changed_keeps_to_its_window_and_lists_a_file_copied_in_with_an_old_date(
    files: EngineFiles, home: Path
) -> None:
    now = time.time()
    put(home, "Documents/old.md", changed=now - 86_400 * 30)
    put(home, "Documents/new.md", changed=now - 10)
    put(home, "Documents/later.md", changed=now + 3_600)

    answer = await changed(files, since=now - 3_600, before=now + 60)

    assert listed(answer) == ["~/Documents/new.md", "~/Documents/old.md"]


async def test_files_changed_comes_a_page_at_a_time(files: EngineFiles, home: Path) -> None:
    for n in range(engine_files.PAGE_FILES + 5):
        put(home, f"Documents/note {n:02}.md", changed=T + n)

    first = await changed(files)
    rest = await changed(files, cursor=first["cursor"])

    assert len(first["files"]) == engine_files.PAGE_FILES
    assert rest["cursor"] is None
    every = listed(first) + listed(rest)
    assert every == [f"~/Documents/note {n:02}.md" for n in reversed(range(55))]


async def test_a_folder_switched_off_in_config_yaml_lists_nothing(
    files: EngineFiles, home: Path
) -> None:
    put(home, "Documents/plan.md")
    put(home, "Downloads/MSA.pdf")
    config("files:\n  downloads: off\n")

    assert listed(await changed(files)) == ["~/Documents/plan.md"]
    assert files.files_open() == frozenset({"desktop", "documents"})


async def test_files_false_switches_every_folder_off(files: EngineFiles, home: Path) -> None:
    put(home, "Documents/plan.md")
    config("files: false\n")

    assert listed(await changed(files)) == []
    assert files.files_open() == frozenset()


async def test_documents_mounted_in_atlas_own_folder_are_listed(
    files: EngineFiles, home: Path
) -> None:
    mounted = paths.mounted_documents()
    mounted.mkdir(parents=True)
    put(mounted, "Acme/brief.md")

    answer = await changed(files)

    assert listed(answer) == [f"{mounted}/Acme/brief.md"]
    assert "mounted" in files.files_open()


async def test_documents_mounted_where_the_image_names_them_are_listed_and_read(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mounted = tmp_path / "documents"
    monkeypatch.setenv("ATLAS_DOCUMENTS", str(mounted))
    put(mounted, "Acme/brief.md", "Acme renews in March")
    files = EngineFiles("linux", home, name="Framework")

    answer = await changed(files)
    data, _ = await read_whole(files, f"{mounted}/Acme/brief.md")

    assert listed(answer) == [f"{mounted}/Acme/brief.md"]
    assert "mounted" in files.files_open()
    assert data == b"Acme renews in March"


async def test_a_link_out_of_the_folders_to_where_keys_are_kept_is_never_listed(
    files: EngineFiles, home: Path
) -> None:
    put(home, ".ssh/notes.md", "secret")
    (home / "Documents/notes.md").symlink_to(home / ".ssh/notes.md")
    (home / "Documents/ssh").symlink_to(home / ".ssh")
    keys = paths.atlas_home() / "keys.txt"
    put(keys.parent, "keys.txt", "DEEPSEEK_API_KEY=x")
    (home / "Documents/keys.txt").symlink_to(keys)

    assert listed(await changed(files)) == []


@pytest.mark.parametrize("place", [".ssh", ".password-store"])
async def test_a_place_off_limits_that_is_a_link_into_the_folders_is_never_listed_or_read(
    files: EngineFiles, home: Path, place: str
) -> None:
    put(home, "Documents/keys/bank.md", "the bank's sign-in")
    put(home, "Documents/Acme notes.md")
    (home / place).symlink_to(home / "Documents/keys")

    assert listed(await changed(files)) == ["~/Documents/Acme notes.md"]
    with pytest.raises(Refused) as refused:
        await files.ask(
            "files.read", {"path": "~/Documents/keys/bank.md", "fingerprint": None, "offset": 0}
        )
    assert refused.value.code == "off_limits"


async def test_files_changed_says_a_folder_was_left_unread_past_its_bound(
    files: EngineFiles, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engine_files, "MOST_WALKED", 5)
    for n in range(10):
        put(home, f"Documents/note {n}.md")

    answer = await changed(files)

    assert answer["incomplete_folders"] == ["~/Documents/"]


async def test_files_scope_says_whether_a_path_is_in_the_background_reach(
    files: EngineFiles, home: Path
) -> None:
    put(home, "Documents/plan.md")
    put(home, "Downloads/MSA.pdf")
    put(home, "Documents/node_modules/x.md")
    config("files:\n  downloads: off\n")

    async def scope(path: str, *, folder: bool = False) -> tuple[bool, bool]:
        answer = await files.ask("files.scope", {"path": path, "folder": folder})
        return answer["eligible"], answer["present"]

    assert await scope("~/Documents/plan.md") == (True, True)
    assert await scope("~/Documents/", folder=True) == (True, True)
    assert await scope("~/Downloads/MSA.pdf") == (False, True)
    assert await scope("~/Documents/node_modules/x.md") == (False, True)
    assert await scope("~/Documents/gone.md") == (False, False)
    assert await scope("~/.ssh/id_rsa") == (False, False)


async def read_whole(files: EngineFiles, path: str) -> tuple[bytes, Json]:
    data, fingerprint = b"", None
    while True:
        answer = await files.ask(
            "files.read", {"path": path, "fingerprint": fingerprint, "offset": len(data)}
        )
        data += base64.b64decode(answer["data"])
        fingerprint = answer["fingerprint"]
        if answer["end"]:
            return data, answer


async def test_files_read_sends_a_file_a_chunk_at_a_time(files: EngineFiles, home: Path) -> None:
    content = os.urandom(engine_file_reach.CHUNK_BYTES + 10)
    put(home, "Documents/deck.pdf", content, changed=T)

    data, last = await read_whole(files, f"{home}/Documents/deck.pdf")

    assert data == content
    assert last["path"] == "~/Documents/deck.pdf"
    assert last["fingerprint"] == hashlib.sha256(content).hexdigest()
    assert last["changed"] == T


async def test_files_read_refuses_a_file_that_changed_while_it_was_read(
    files: EngineFiles, home: Path
) -> None:
    put(home, "Documents/plan.md", "one")
    first = await files.ask(
        "files.read", {"path": "~/Documents/plan.md", "fingerprint": None, "offset": 0}
    )
    put(home, "Documents/plan.md", "two")

    with pytest.raises(Refused) as refused:
        await files.ask(
            "files.read",
            {"path": "~/Documents/plan.md", "fingerprint": first["fingerprint"], "offset": 0},
        )

    assert refused.value.code == "changed"


@pytest.mark.parametrize(
    "path",
    ["~/.ssh/id_rsa", "~/Documents/id_rsa", "~/Documents/.env", "~/Documents/linked"],
)
async def test_files_read_never_opens_where_keys_are_kept(
    files: EngineFiles, home: Path, path: str
) -> None:
    put(home, ".ssh/id_rsa", "-----BEGIN OPENSSH PRIVATE KEY-----")
    put(home, "Documents/id_rsa", "-----BEGIN OPENSSH PRIVATE KEY-----")
    put(home, "Documents/.env", "KEY=1")
    (home / "Documents/linked").symlink_to(home / ".ssh/id_rsa")

    with pytest.raises(Refused) as refused:
        await files.ask("files.read", {"path": path, "fingerprint": None, "offset": 0})

    assert refused.value.code == "off_limits"
    assert "PRIVATE KEY" not in refused.value.message


async def test_files_read_keeps_to_the_folders_switched_on(files: EngineFiles, home: Path) -> None:
    put(home, "notes.md")
    put(home, "Downloads/MSA.pdf")
    config("files:\n  downloads: off\n")

    with pytest.raises(Refused) as outside:
        await files.ask("files.read", {"path": "~/notes.md", "fingerprint": None, "offset": 0})
    with pytest.raises(Refused) as off:
        await files.ask(
            "files.read", {"path": "~/Downloads/MSA.pdf", "fingerprint": None, "offset": 0}
        )
    with pytest.raises(Refused) as missing:
        await files.ask(
            "files.read", {"path": "~/Documents/gone.md", "fingerprint": None, "offset": 0}
        )

    assert outside.value.code == "bad_request"
    assert "Desktop and Documents" in outside.value.message
    assert off.value.code == "switched_off"
    assert missing.value.code == "not_found"


async def test_an_ask_files_does_not_answer_here_is_refused(files: EngineFiles) -> None:
    with pytest.raises(Refused) as refused:
        await files.ask("files.open", {"path": "~/Documents/x.md", "how": "app"})

    assert refused.value.code == "bad_request"


SECRETS = {
    ".ssh/server-notes.txt": "SECRETMARKER ssh host notes",
    ".aws/credentials.txt": "SECRETMARKER aws_secret_access_key",
    ".git-credentials": "https://dana:SECRETMARKER@github.com",
    ".netrc": "machine example.com password SECRETMARKER",
    "project/.ssh/config.md": "SECRETMARKER Host acme",
    "backup/home/.docker/config.json": '{"auths": "SECRETMARKER"}',
    "backup/home/.config/gcloud/notes.md": "SECRETMARKER gcloud",
}
ORDINARY = {
    "notes.md": "SECRETMARKER is the codename of the Acme launch",
    "ssh-notes/plan.md": "SECRETMARKER rollout plan",
    "project/.docker/README.md": "how the project builds",
}


@pytest.fixture(params=["mounted", "documents"])
def open_folder(
    request: pytest.FixtureRequest, home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, str]:
    if request.param == "documents":
        return home / "Documents", "~/Documents"
    mounted = tmp_path / "documents"
    mounted.mkdir()
    monkeypatch.setenv("ATLAS_DOCUMENTS", str(mounted))
    return mounted, str(mounted)


async def test_secrets_anywhere_in_an_open_folder_are_never_listed_searched_read_or_changed(
    home: Path, open_folder: tuple[Path, str]
) -> None:
    folder, shown = open_folder
    for path, text in {**SECRETS, **ORDINARY}.items():
        put(folder, path, text)
    files = EngineFiles("linux", home, name="Framework")

    async def entries(path: str) -> list[str]:
        answer = await files.ask("files.list", {"path": path, "hidden": True, "limit": 50})
        return [entry["name"] for entry in answer["entries"]]

    async def search(**asked: Any) -> list[str]:
        params = {"words": None, "name": None, "kind": None, "folder": None}
        params |= {"changed_after": None, "changed_before": None, "limit": 50, **asked}
        answer = await files.ask("files.search", params)
        return [found["path"] for found in answer["files"]]

    assert await entries(shown) == ["backup", "project", "ssh-notes", "notes.md"]
    assert await entries(f"{shown}/project") == [".docker"]
    assert await entries(f"{shown}/backup/home") == [".config", ".docker"]
    assert await search(words="SECRETMARKER") == [f"{shown}/notes.md", f"{shown}/ssh-notes/plan.md"]
    assert await search(name="ssh") == [f"{shown}/ssh-notes"]
    assert await search(name="credentials") == []
    assert listed(await changed(files)) == [f"{shown}/notes.md", f"{shown}/ssh-notes/plan.md"]
    data, _ = await read_whole(files, f"{shown}/project/.docker/README.md")
    assert data == b"how the project builds"
    for path in SECRETS:
        with pytest.raises(Refused) as refused:
            await files.ask(
                "files.read", {"path": f"{shown}/{path}", "fingerprint": None, "offset": 0}
            )
        assert refused.value.code == "off_limits", path
    for place in (".ssh", "project/.ssh", ".aws"):
        with pytest.raises(Refused) as refused:
            await entries(f"{shown}/{place}")
        assert refused.value.code == "off_limits", place


def junction(link: Path, target: Path) -> None:
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True
    )


@pytest.mark.skipif(sys.platform != "win32", reason="a junction is Windows's link to a folder")
async def test_a_junction_to_a_folder_is_never_walked_into(
    files: EngineFiles, home: Path, tmp_path: Path
) -> None:
    put(tmp_path, "elsewhere/notes.md")
    junction(home / "Documents" / "linked", tmp_path / "elsewhere")
    junction(home / "Documents" / "My Music", tmp_path / "gone")

    answer = await changed(files)

    assert listed(answer) == []
    assert answer["incomplete_folders"] == []


@pytest.mark.skipif(sys.platform != "win32", reason="a junction is Windows's link to a folder")
async def test_an_appdata_that_is_a_junction_into_the_folders_is_never_listed_or_read(
    home: Path,
) -> None:
    files = EngineFiles("win32", home, name="Framework")
    put(home, "Documents/moved/Chrome/Login Data.txt", "the bank's sign-in")
    put(home, "Documents/Acme notes.md")
    junction(home / "AppData", home / "Documents" / "moved")

    assert listed(await changed(files)) == ["~/Documents/Acme notes.md"]
    for path in ("~/Documents/moved/Chrome/Login Data.txt", "~/AppData/Chrome/Login Data.txt"):
        with pytest.raises(Refused) as refused:
            await files.ask("files.read", {"path": path, "fingerprint": None, "offset": 0})
        assert refused.value.code == "off_limits", path


@pytest.mark.skipif(sys.platform != "win32", reason="a junction is Windows's link to a folder")
async def test_a_junction_from_documents_into_appdata_is_never_listed_or_read(
    home: Path,
) -> None:
    files = EngineFiles("win32", home, name="Framework")
    put(home, "AppData/Roaming/Microsoft/Protect/key.txt", "a DPAPI key")
    junction(home / "Documents" / "protect", home / "AppData/Roaming/Microsoft/Protect")

    assert listed(await changed(files)) == []
    with pytest.raises(Refused) as refused:
        await files.ask(
            "files.read", {"path": "~/Documents/protect/key.txt", "fingerprint": None, "offset": 0}
        )
    assert refused.value.code == "off_limits"


async def test_whole_disk_chat_reads_outside_wiki_folders_only_when_opted_in(
    files: EngineFiles, home: Path
) -> None:
    put(home, "work/project.md", "secret project plan")
    put(home, "Downloads/invoice.pdf", b"%PDF")
    config("files:\n  downloads: off\n")

    # Even with whole_disk=True in params, refused until config.yaml opts in.
    with pytest.raises(Refused) as refused:
        await files.ask(
            "files.read",
            {"path": "~/work/project.md", "fingerprint": None, "offset": 0, "whole_disk": True},
        )
    assert refused.value.code == "bad_request"

    config("files:\n  downloads: off\n  whole_disk: true\n")

    # Background / non-whole_disk request still stays confined.
    with pytest.raises(Refused) as refused:
        await files.ask(
            "files.read", {"path": "~/work/project.md", "fingerprint": None, "offset": 0}
        )
    assert refused.value.code == "bad_request"

    # files.changed and files.scope always remain confined to enabled Wiki folders.
    assert listed(await changed(files)) == []
    scoped = await files.ask("files.scope", {"path": "~/work/project.md", "folder": False})
    assert scoped["eligible"] is False

    # Chat whole_disk=True reads outside Wiki folders and in switched-off Wiki folders.
    got = await files.ask(
        "files.read",
        {"path": "~/work/project.md", "fingerprint": None, "offset": 0, "whole_disk": True},
    )
    assert base64.b64decode(got["data"]) == b"secret project plan"
    got_dl = await files.ask(
        "files.read",
        {"path": "~/Downloads/invoice.pdf", "fingerprint": None, "offset": 0, "whole_disk": True},
    )
    assert base64.b64decode(got_dl["data"]) == b"%PDF"


async def test_whole_disk_chat_still_blocks_secrets_and_standin_escapes(
    home: Path, tmp_path: Path
) -> None:
    real_home = tmp_path / "real_home"
    put(real_home, "Documents/private.md", "real account")
    put(home, ".ssh/id_rsa", "PRIVATE")
    put(home, "work/.env", "TOKEN=1")
    put(home, "work/ok.md", "ok")
    (home / "work/escape.md").symlink_to(real_home / "Documents/private.md")
    config("files:\n  whole_disk: true\n")
    files = EngineFiles("linux", home, name="Framework", account_home=real_home)

    got = await files.ask(
        "files.read",
        {"path": "~/work/ok.md", "fingerprint": None, "offset": 0, "whole_disk": True},
    )
    assert base64.b64decode(got["data"]) == b"ok"

    for blocked in (
        "~/.ssh/id_rsa",
        "~/work/.env",
        "~/work/escape.md",
        str(real_home / "Documents/private.md"),
    ):
        with pytest.raises(Refused) as refused:
            await files.ask(
                "files.read",
                {"path": blocked, "fingerprint": None, "offset": 0, "whole_disk": True},
            )
        assert refused.value.code == "off_limits", blocked


def test_save_files_whole_disk_preserves_existing_folder_switches() -> None:
    from atlas import config as atlas_config
    from atlas.devices import local_folders

    config("files: false\n")
    assert local_folders.whole_disk_enabled() is False

    # Saving False when files: false keeps files: false.
    atlas_config.save_files_whole_disk(enabled=False)
    assert local_folders.whole_disk_enabled() is False

    # Saving True when files: false preserves desktop/documents/downloads: False.
    atlas_config.save_files_whole_disk(enabled=True)
    assert local_folders.whole_disk_enabled() is True
    saved = atlas_config.setting("files")
    assert isinstance(saved, dict)
    assert saved["desktop"] is False
    assert saved["documents"] is False
    assert saved["downloads"] is False
    assert saved["whole_disk"] is True

    # Preserves custom settings like home and downloads: false when toggling back off.
    config("files:\n  home: /tmp/custom\n  downloads: false\n")
    atlas_config.save_files_whole_disk(enabled=True)
    saved = atlas_config.setting("files")
    assert saved == {"home": "/tmp/custom", "downloads": False, "whole_disk": True}
    atlas_config.save_files_whole_disk(enabled=False)
    assert atlas_config.setting("files") == {
        "home": "/tmp/custom",
        "downloads": False,
        "whole_disk": False,
    }
