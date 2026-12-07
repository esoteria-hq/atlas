"""An engine whose profile holds sign-ins or Vault items sealed with the Vault key, started without
ATLAS_VAULT_KEY, stops at once with one message naming the profile and the key file, and exit
code 78, so a deploy missing the key fails loudly instead of every sign-in failing quietly. A
profile with nothing sealed starts without a key, as a fresh install does. A key that opens none of
what the profile sealed stops it the same way."""

import base64
import io
import os
import re
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import httpx
import pytest

from atlas import paths
from atlas.cli import main
from atlas.integrations.tokens import save_key, write_plain
from atlas.store import vault
from atlas.store.db import connect
from atlas.vault_entries import ContactDetails
from atlas.vault_key_needed import refuse_without_vault_key
from tests.fakes.unix_server import short_dir
from tests.waits import HANG_GUARD, until

REFUSED = 78
ANOTHER_KEY = base64.urlsafe_b64encode(bytes(range(1, 33))).decode()


@pytest.fixture
def socket_dir() -> Iterator[Path]:
    with short_dir() as d:
        yield d


def _engine(command: str, *more: str) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [sys.executable, "-c", "from atlas.cli import main; main()", command, *more],
        env=dict(os.environ),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _refused(command: str, *more: str) -> str:
    engine = _engine(command, *more)
    try:
        _, said = engine.communicate(timeout=HANG_GUARD)
    except subprocess.TimeoutExpired:
        engine.kill()
        engine.communicate()
        raise AssertionError(f"`atlas {command}` started without its Vault key") from None
    assert engine.returncode == REFUSED, said
    return said


def _answers_health(socket_dir: Path) -> None:
    main(["migrate"])
    sys.stdin = io.StringIO("user-token\n")
    try:
        main(["token", "set"])
    finally:
        sys.stdin = sys.__stdin__
    socket = socket_dir / "serve.sock"
    engine = _engine("serve", "--uds", str(socket))

    def health(client: httpx.Client) -> httpx.Response | None:
        assert engine.poll() is None, engine.communicate()[1]
        try:
            return client.get(
                "http://profile/health", headers={"Authorization": "Bearer user-token"}
            )
        except httpx.TransportError:
            return None

    try:
        with httpx.Client(transport=httpx.HTTPTransport(uds=str(socket))) as client:
            assert until(lambda: health(client)).status_code == 200
    finally:
        engine.terminate()
        try:
            engine.communicate(timeout=HANG_GUARD)
        except subprocess.TimeoutExpired:
            engine.kill()
            engine.communicate()


def _a_pasted_key_is_sealed() -> None:
    save_key("conn-instantly", "inst-key-for-the-refusal-test")


def _a_vault_item_is_sealed() -> None:
    with closing(connect()) as database:
        vault.save_contact(
            database, ContactDetails(label="Home", emails=["dana@example.com"]), now=1.0
        )


def _a_write_was_cut_short() -> None:
    """The database as a process killed mid-write leaves it outside WAL: a hot journal, which only
    a connection that may write rolls back."""
    with closing(sqlite3.connect(paths.database())) as database:
        database.execute("PRAGMA journal_mode=DELETE")
        database.execute("CREATE TABLE notes (body)")
        database.executemany("INSERT INTO notes VALUES (?)", [(b"x" * 1000,)] * 2000)
        database.commit()
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import os, sqlite3, sys\n"
            "database = sqlite3.connect(sys.argv[1], isolation_level=None)\n"
            "database.execute('PRAGMA cache_size=1')\n"
            "database.execute('BEGIN')\n"
            "database.execute('UPDATE notes SET body = randomblob(1000)')\n"
            "os._exit(0)",
            str(paths.database()),
        ],
        check=True,
    )
    assert Path(f"{paths.database()}-journal").exists()


def _profile(home: Path) -> dict[str, bytes]:
    """The profile's files, less the empty log and index SQLite makes beside a WAL database for
    anything that reads it."""
    return {
        str(path.relative_to(home)): path.read_bytes()
        for path in sorted(home.rglob("*"))
        if path.is_file() and not path.name.endswith(("-wal", "-shm"))
    }


def _refused_here(capsys: pytest.CaptureFixture[str], *argv: str) -> str:
    with pytest.raises(SystemExit) as refused:
        main(list(argv))
    assert refused.value.code == REFUSED
    return capsys.readouterr().err


def test_serve_refuses_a_profile_with_a_sealed_sign_in_and_no_vault_key(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _a_pasted_key_is_sealed()
    monkeypatch.delenv("ATLAS_VAULT_KEY")
    monkeypatch.setattr(sys, "platform", "linux")

    said = _refused_here(capsys, "serve", "--port", "0")

    assert said.strip().splitlines() == [
        f"The Vault key is missing. {isolated_home} holds sign-ins or Vault items sealed with its"
        " Vault key, and this engine has no ATLAS_VAULT_KEY, so each of them would fail. Put the"
        " profile's key back, as a new key won't open them: add the line"
        f" ATLAS_VAULT_KEY=<the profile's key> to {isolated_home / 'keys.env'}. Then start Atlas"
        " again: run the installer again, or systemctl --user restart atlas where systemd runs it."
    ]


def test_on_a_mac_the_refusal_names_the_keychain_and_atlas_starts_again_by_itself(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _a_pasted_key_is_sealed()
    monkeypatch.delenv("ATLAS_VAULT_KEY")
    monkeypatch.setattr(sys, "platform", "darwin")

    said = _refused_here(capsys, "serve", "--port", "0")

    assert said.strip().endswith(
        f" to {isolated_home / 'keys.env'}. On a Mac, Atlas keeps the key in the login Keychain,"
        " under ai.esoteria.atlas (Keychain Access shows it): unlock the Keychain, or put the key"
        f" in {isolated_home / 'keys.env'}. Atlas then starts again by itself within 10 seconds."
    )


def test_serve_refuses_a_vault_key_that_isnt_one_and_leaves_its_words_for_the_app(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", "not-a-key")
    monkeypatch.setattr(sys, "platform", "linux")

    said = _refused_here(capsys, "serve", "--port", "0")

    assert said.strip().splitlines() == [
        "The Vault key isn't valid. This engine's ATLAS_VAULT_KEY isn't a 32-byte key in URL-safe"
        " base64 (44 characters, as the installer makes one), so no sign-in or Vault item could be"
        " sealed or opened with it. Put the profile's own key in"
        f" {isolated_home / 'keys.env'}, on the line ATLAS_VAULT_KEY=<the profile's key>. Then"
        " start Atlas again: run the installer again, or systemctl --user restart atlas where"
        " systemd runs it."
    ]
    assert (isolated_home / "engine-cant-start.txt").read_text() == said


def test_a_vault_key_that_isnt_one_is_refused_where_the_profile_folder_isnt_made_yet(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    home = tmp_path / "not-made-yet"
    monkeypatch.setenv("ATLAS_HOME", str(home))
    monkeypatch.setenv("ATLAS_VAULT_KEY", "not-a-key")

    said = _refused("serve", "--port", "0")

    assert said.startswith("The Vault key isn't valid."), said
    assert not home.exists()


def test_in_docker_a_vault_key_that_isnt_one_is_fixed_from_the_volume_and_docker_restart(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", "not-a-key")
    monkeypatch.setenv("ATLAS_IN_DOCKER", "1")
    monkeypatch.setattr(sys, "platform", "linux")

    said = _refused_here(capsys, "serve", "--port", "0")

    assert said.strip().endswith(
        f" Put the profile's own key in {isolated_home / 'keys.env'}, on the line"
        " ATLAS_VAULT_KEY=<the profile's key>. In Docker, do that from a container of its own on"
        " the same volume (docker run --rm -it -v atlas-data:/data --entrypoint sh"
        " ghcr.io/esoteria-hq/atlas), then run docker restart atlas."
    ), said


def test_the_image_tells_its_engine_it_runs_in_docker() -> None:
    """The image's ENV line is all a test here can see: building and running the image needs
    Docker, which the suite doesn't have, and without the line the engine in a container gives the
    native installer's words."""
    dockerfile = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text()

    assert re.search(r"^\s+ATLAS_IN_DOCKER=1\b", dockerfile, re.MULTILINE)


def test_worker_refuses_a_vault_key_that_isnt_one_in_one_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", "not-a-key")

    said = _refused("worker").strip().splitlines()

    assert len(said) == 1, said
    assert said[0].startswith("The Vault key isn't valid.")


def test_worker_refuses_a_profile_with_a_sealed_sign_in_and_no_vault_key(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    _a_pasted_key_is_sealed()
    monkeypatch.delenv("ATLAS_VAULT_KEY")

    said = _refused("worker")

    assert f"The Vault key is missing. {isolated_home} holds sign-ins or Vault items" in said


def test_serve_refuses_a_profile_whose_vault_holds_an_item_and_no_vault_key(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    _a_vault_item_is_sealed()
    monkeypatch.delenv("ATLAS_VAULT_KEY")

    said = _refused("serve", "--port", "0")

    assert f"The Vault key is missing. {isolated_home} holds sign-ins or Vault items" in said


def test_a_refusal_leaves_only_its_words_for_the_app_and_says_them_again(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    _a_pasted_key_is_sealed()
    monkeypatch.delenv("ATLAS_VAULT_KEY")
    before = _profile(isolated_home)

    first = _refused("serve", "--port", "0")
    after_one = _profile(isolated_home)
    second = _refused("serve", "--port", "0")

    assert second == first
    assert after_one == {**before, "engine-cant-start.txt": first.encode()}
    assert _profile(isolated_home) == after_one


def test_a_server_profile_is_told_of_the_servers_key_file(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    _a_pasted_key_is_sealed()
    monkeypatch.delenv("ATLAS_VAULT_KEY")

    said = _refused("serve", "--profile", "dana", "--port", "0")

    assert said.strip().endswith(
        "add the line ATLAS_VAULT_KEY=<the profile's key> to /etc/atlas/keys.env. Then restart"
        " this profile's engine service."
    )


def test_serve_starts_on_a_sealed_profile_with_its_vault_key_and_takes_the_words_away(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path, socket_dir: Path
) -> None:
    _a_pasted_key_is_sealed()
    _a_vault_item_is_sealed()
    key = os.environ["ATLAS_VAULT_KEY"]
    monkeypatch.delenv("ATLAS_VAULT_KEY")
    _refused("serve", "--port", "0")
    monkeypatch.setenv("ATLAS_VAULT_KEY", key)

    _answers_health(socket_dir)

    assert not (isolated_home / "engine-cant-start.txt").exists()


def test_serve_refuses_before_it_loads_the_engine(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    _a_pasted_key_is_sealed()
    monkeypatch.delenv("ATLAS_VAULT_KEY")
    monkeypatch.setitem(sys.modules, "atlas.api.app", None)

    with pytest.raises(SystemExit) as refused:
        main(["serve", "--port", "0"])

    assert refused.value.code == REFUSED


def test_serve_with_its_key_takes_the_words_away_before_it_loads_the_engine(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    _a_pasted_key_is_sealed()
    (isolated_home / "engine-cant-start.txt").write_text("An engine without its key said this.\n")
    monkeypatch.setitem(sys.modules, "atlas.api.app", None)

    with pytest.raises(ImportError):
        main(["serve", "--port", "0"])

    assert not (isolated_home / "engine-cant-start.txt").exists()


def test_a_database_a_write_left_unfinished_never_stops_an_engine_without_a_key(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    _a_write_was_cut_short()
    monkeypatch.delenv("ATLAS_VAULT_KEY")
    before = _profile(isolated_home)

    refuse_without_vault_key()

    assert _profile(isolated_home) == before


def test_serve_refuses_a_vault_key_another_profile_sealed_its_sign_ins_with(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _a_pasted_key_is_sealed()
    monkeypatch.setenv("ATLAS_VAULT_KEY", ANOTHER_KEY)
    monkeypatch.setattr(sys, "platform", "linux")

    said = _refused_here(capsys, "serve", "--port", "0")

    assert said.strip().splitlines() == [
        f"The Vault key doesn't match: {isolated_home} was sealed with another key, so this"
        " engine's ATLAS_VAULT_KEY opens none of its sign-ins or Vault items, and what it sealed"
        " now would open only with this one. Put the profile's own key in"
        f" {isolated_home / 'keys.env'}, on the line ATLAS_VAULT_KEY=<the profile's key>. Then"
        " start Atlas again: run the installer again, or systemctl --user restart atlas where"
        " systemd runs it."
    ]
    assert (isolated_home / "engine-cant-start.txt").read_text() == said


def test_serve_refuses_a_vault_key_another_profile_sealed_its_vault_with(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    _a_vault_item_is_sealed()
    monkeypatch.setenv("ATLAS_VAULT_KEY", ANOTHER_KEY)

    said = _refused("serve", "--port", "0")

    assert said.startswith(f"The Vault key doesn't match: {isolated_home} was sealed"), said


def test_serve_refuses_a_key_one_stray_sign_in_opens_but_the_vault_doesnt(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    _a_vault_item_is_sealed()
    _a_pasted_key_is_sealed()
    monkeypatch.setenv("ATLAS_VAULT_KEY", ANOTHER_KEY)
    save_key("conn-stray", "sealed-with-another-key")

    said = _refused("serve", "--port", "0")

    assert said.startswith(f"The Vault key doesn't match: {isolated_home} was sealed"), said


def test_an_engine_with_its_key_starts_on_a_profile_named_from_the_folder_it_runs_in(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    _a_vault_item_is_sealed()
    monkeypatch.chdir(isolated_home.parent)
    monkeypatch.setenv("ATLAS_HOME", isolated_home.name)

    refuse_without_vault_key()

    assert not (isolated_home / "engine-cant-start.txt").exists()


@pytest.mark.parametrize("the_vault", ["holds nothing sealed", "holds an item"])
def test_a_sign_in_copied_in_under_another_name_never_stops_an_engine_with_its_key(
    isolated_home: Path, the_vault: str
) -> None:
    if the_vault == "holds an item":
        _a_vault_item_is_sealed()
    _a_pasted_key_is_sealed()
    [sealed] = paths.credentials_dir().glob("*.json")
    (paths.credentials_dir() / "conn-copied.json").write_bytes(sealed.read_bytes())

    refuse_without_vault_key()

    assert not (isolated_home / "engine-cant-start.txt").exists()


def test_a_database_a_write_left_unfinished_never_stops_an_engine_with_a_key(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    _a_write_was_cut_short()
    monkeypatch.setenv("ATLAS_VAULT_KEY", ANOTHER_KEY)
    before = _profile(isolated_home)

    refuse_without_vault_key()

    assert _profile(isolated_home) == before


def test_serve_starts_without_a_vault_key_when_nothing_is_sealed(
    monkeypatch: pytest.MonkeyPatch, socket_dir: Path
) -> None:
    write_plain(paths.credentials_dir() / "conn-older.json", {"key": "an-older-atlas-wrote-this"})
    monkeypatch.delenv("ATLAS_VAULT_KEY")

    _answers_health(socket_dir)
