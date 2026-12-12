"""Tests for `atlas export` and `atlas import` portable profile backup and migration."""

import io
import json
import os
import stat
import sys
import tarfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from atlas import cli, paths
from atlas.integrations import tokens
from atlas.store import db, sessions, vault
from atlas.transfer_command import (
    FORMAT_VERSION,
    TransferError,
    export_profile,
    import_profile,
)

NOW = datetime(2026, 12, 12, 7, 0, 0, tzinfo=UTC)


def _seed_profile(
    home: Path, *, vault_key: str | None = None, write_key_to_file: bool = True
) -> None:
    home.mkdir(parents=True, exist_ok=True)
    with paths.profile_at(home):
        with closing(db.connect()) as conn:
            sessions.create_session(
                conn, "sess-1", source="chat", model="deepseek-flash", now=NOW.timestamp()
            )
            sessions.set_title(conn, "sess-1", "Migrated chat", source="derived")
            if vault_key is not None:
                if write_key_to_file:
                    paths.key_file().write_text(
                        f"DEEPSEEK_API_KEY=sk-test\nATLAS_VAULT_KEY={vault_key}\n",
                        encoding="utf-8",
                    )
                prev = os.environ.get("ATLAS_VAULT_KEY")
                os.environ["ATLAS_VAULT_KEY"] = vault_key
                try:
                    vault.save_contact(
                        conn,
                        vault.ContactDetails(
                            label="Work",
                            name="Ada Lovelace",
                            emails=["ada@example.com"],
                        ),
                        now=NOW.timestamp(),
                    )
                    tokens.write_private(
                        paths.credentials_dir() / "demo.json",
                        {"access_token": "secret-token-123"},
                    )
                finally:
                    if prev is None:
                        os.environ.pop("ATLAS_VAULT_KEY", None)
                    else:
                        os.environ["ATLAS_VAULT_KEY"] = prev
        (home / "config.yaml").write_text("self_hosted: true\n", encoding="utf-8")
        (home / "memories").mkdir(exist_ok=True)
        (home / "memories" / "USER.md").write_text("# User\nAda\n", encoding="utf-8")
        (home / "rolodex").mkdir(exist_ok=True)
        (home / "rolodex" / "index.md").write_text("# Rolodex\n", encoding="utf-8")
        # Transient/re-downloadable items that must be excluded from export.
        (home / "models").mkdir(exist_ok=True)
        (home / "models" / "whisper.bin").write_bytes(b"huge-model")
        (home / "atlas-chrome").mkdir(exist_ok=True)
        (home / "atlas-chrome" / "cache.dat").write_bytes(b"chrome-cache")
        (home / "rolodex-index.db").write_bytes(b"transient-index")
        (home / "rolodex.lock").write_text("lock", encoding="utf-8")
        (home / ".atlas-folder-deadbeef.lock").write_text("lock", encoding="utf-8")


@pytest.mark.no_database
def test_export_and_import_round_trip_preserves_db_vault_credentials_and_memories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source-home"
    target = tmp_path / "target-home"
    archive = tmp_path / "backup.tar.gz"
    vault_key = "A" * 43 + "="
    _seed_profile(source, vault_key=vault_key, write_key_to_file=True)
    monkeypatch.delenv("ATLAS_VAULT_KEY", raising=False)

    exported = export_profile(source, archive, now=NOW)

    assert exported.archive == archive
    assert exported.manifest.format_version == FORMAT_VERSION
    assert exported.manifest.includes_database is True
    assert exported.manifest.includes_vault_key is True
    assert exported.manifest.includes_keys_env is True
    assert "profile/models/whisper.bin" not in exported.manifest.files
    assert "profile/atlas-chrome/cache.dat" not in exported.manifest.files
    assert "profile/rolodex-index.db" not in exported.manifest.files
    assert "profile/rolodex.lock" not in exported.manifest.files
    assert "profile/.atlas-folder-deadbeef.lock" not in exported.manifest.files
    if sys.platform != "win32":
        assert stat.S_IMODE(archive.stat().st_mode) == 0o600

    imported = import_profile(archive, target)

    assert imported.vault_warning is None
    assert (target / "config.yaml").read_text(encoding="utf-8") == "self_hosted: true\n"
    assert (target / "memories" / "USER.md").read_text(encoding="utf-8") == "# User\nAda\n"
    assert (target / "rolodex" / "index.md").read_text(encoding="utf-8") == "# Rolodex\n"
    assert not (target / "models").exists()
    assert not (target / "atlas-chrome").exists()
    if sys.platform != "win32":
        assert stat.S_IMODE(target.stat().st_mode) == 0o700
        assert stat.S_IMODE((target / "keys.env").stat().st_mode) == 0o600
        assert stat.S_IMODE((target / "credentials").stat().st_mode) == 0o700
        assert stat.S_IMODE((target / "credentials" / "demo.json").stat().st_mode) == 0o600

    with paths.profile_at(target):
        with closing(db.connect()) as conn:
            row = conn.execute("SELECT title FROM sessions WHERE id = 'sess-1'").fetchone()
            assert row is not None and row[0] == "Migrated chat"
            assert vault.opens_with(conn, tokens.vault_key_bytes(vault_key) or b"")
        restored_key = (target / "keys.env").read_text(encoding="utf-8")
        assert f"ATLAS_VAULT_KEY={vault_key}" in restored_key
        monkeypatch.setenv("ATLAS_VAULT_KEY", vault_key)
        loaded = tokens.read_private(paths.credentials_dir() / "demo.json")
        assert loaded == {"access_token": "secret-token-123"}


@pytest.mark.no_database
def test_export_pulls_vault_key_from_os_keychain_when_absent_from_keys_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "mac-home"
    target = tmp_path / "linux-home"
    archive = tmp_path / "mac-to-linux.tar.gz"
    vault_key = "B" * 43 + "="
    _seed_profile(source, vault_key=vault_key, write_key_to_file=False)
    monkeypatch.delenv("ATLAS_VAULT_KEY", raising=False)
    monkeypatch.setattr(
        "atlas.key_file.os_keychain_vault_key",
        lambda: (vault_key, "keychain"),
    )

    exported = export_profile(source, archive, now=NOW)
    assert exported.manifest.includes_vault_key is True
    assert exported.vault_key_source == "keychain"

    imported = import_profile(archive, target)
    assert imported.vault_warning is None
    assert f"ATLAS_VAULT_KEY={vault_key}" in (target / "keys.env").read_text(encoding="utf-8")


@pytest.mark.no_database
def test_export_refuses_sealed_profile_when_vault_key_unavailable_unless_opted_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "locked-home"
    archive = tmp_path / "no-key.tar.gz"
    vault_key = "C" * 43 + "="
    _seed_profile(source, vault_key=vault_key, write_key_to_file=False)
    monkeypatch.delenv("ATLAS_VAULT_KEY", raising=False)
    monkeypatch.setattr("atlas.key_file.os_keychain_vault_key", lambda: None)

    with pytest.raises(TransferError, match="ATLAS_VAULT_KEY"):
        export_profile(source, archive, now=NOW)

    exported = export_profile(source, archive, include_vault_key=False, now=NOW)
    assert exported.manifest.includes_vault_key is False

    target = tmp_path / "target-without-key"
    imported = import_profile(archive, target)
    assert imported.vault_warning is not None
    assert "ATLAS_VAULT_KEY" in imported.vault_warning


@pytest.mark.no_database
def test_import_refuses_non_empty_target_without_force_and_overwrites_with_force(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "src"
    target = tmp_path / "dst"
    archive = tmp_path / "atlas.tar.gz"
    _seed_profile(source)
    monkeypatch.delenv("ATLAS_VAULT_KEY", raising=False)
    export_profile(source, archive, now=NOW)

    target.mkdir()
    (target / "config.yaml").write_text("existing: true\n", encoding="utf-8")
    (target / "atlas.db-wal").write_bytes(b"stale-wal")

    with pytest.raises(TransferError, match="--force"):
        import_profile(archive, target)

    import_profile(archive, target, force=True)
    assert (target / "config.yaml").read_text(encoding="utf-8") == "self_hosted: true\n"
    assert not (target / "atlas.db-wal").exists()


@pytest.mark.no_database
def test_import_rejects_path_traversal_and_symlinks(tmp_path: Path) -> None:
    bad_traversal = tmp_path / "traversal.tar.gz"
    manifest = json.dumps({"format_version": FORMAT_VERSION}).encode()
    with tarfile.open(bad_traversal, "w:gz") as tar:
        info = tarfile.TarInfo("manifest.json")
        info.size = len(manifest)
        tar.addfile(info, io.BytesIO(manifest))
        evil = tarfile.TarInfo("profile/../../escape.txt")
        evil.size = 4
        tar.addfile(evil, io.BytesIO(b"nope"))

    with pytest.raises(TransferError, match="unsafe"):
        import_profile(bad_traversal, tmp_path / "out-1")

    bad_symlink = tmp_path / "symlink.tar.gz"
    with tarfile.open(bad_symlink, "w:gz") as tar:
        info = tarfile.TarInfo("manifest.json")
        info.size = len(manifest)
        tar.addfile(info, io.BytesIO(manifest))
        link = tarfile.TarInfo("profile/link")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/passwd"
        tar.addfile(link)

    with pytest.raises(TransferError, match="unsupported"):
        import_profile(bad_symlink, tmp_path / "out-2")


@pytest.mark.no_database
def test_cli_export_and_import_subcommands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "cli-src"
    target = tmp_path / "cli-dst"
    archive = tmp_path / "cli-backup.tar.gz"
    _seed_profile(source)
    monkeypatch.delenv("ATLAS_VAULT_KEY", raising=False)

    monkeypatch.setenv("ATLAS_HOME", str(source))
    cli.main(["export", str(archive)])
    out_export = capsys.readouterr().out
    assert "Exported" in out_export
    assert archive.is_file()

    monkeypatch.setenv("ATLAS_HOME", str(target))
    cli.main(["import", str(archive)])
    out_import = capsys.readouterr().out
    assert "Imported" in out_import
    assert (target / "config.yaml").is_file()
