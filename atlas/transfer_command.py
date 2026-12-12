"""Portable backup and migration for a Self-hosted Atlas profile: `atlas export` and `atlas import`.

Exports a consistent online SQLite backup (`sqlite3.Connection.backup`), memories, Rolodex pages,
configuration, and credentials into a `0600` `.tar.gz` archive while excluding host-specific
caches, locks, Chrome profiles, and re-downloadable local speech models. When the Vault key lives
in the OS secret store (such as macOS Keychain), export embeds it into the archive's `keys.env`
unless `--no-vault-key` is passed so the archive restores cleanly on macOS, Linux, Windows, or
Docker.
"""

import argparse
import io
import json
import os
import shutil
import sqlite3
import sys
import tarfile
import tempfile
from collections.abc import Callable
from contextlib import closing, suppress
from dataclasses import asdict, dataclass
from datetime import datetime
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as package_version
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, cast

from atlas import key_file, paths
from atlas.integrations import tokens
from atlas.store import vault

if TYPE_CHECKING:
    from atlas.linear_event_setup import CommandParsers

FORMAT_VERSION = 1

# Transient, host-bound, or large re-downloadable items excluded from portable backups.
EXCLUDED_TOP_LEVEL: frozenset[str] = frozenset(
    {
        "atlas.db",
        "atlas.db-wal",
        "atlas.db-shm",
        "atlas.db-journal",
        "keys.env",
        "rolodex-index.db",
        "rolodex-index.db-wal",
        "rolodex-index.db-shm",
        "rolodex-held",
        "rolodex.lock",
        "forget-everything.lock",
        ".document-worker.lock",
        "models",
        "atlas-chrome",
        "codex",
        "plans",
        "desktop-crashes",
        "desktop-logs",
        "meeting-outbox",
        "engine-cant-start.txt",
        ".skill-admissions.json",
        "checkout_skills",
        "project_skills",
    }
)

_EXISTING_MARKERS = ("atlas.db", "config.yaml", "credentials", "memories", "keys.env")
_STALE_TARGET_FILES = (
    "atlas.db-wal",
    "atlas.db-shm",
    "atlas.db-journal",
    "rolodex-index.db",
    "rolodex-index.db-wal",
    "rolodex-index.db-shm",
    "engine-cant-start.txt",
)


class TransferError(RuntimeError):
    """Raised when a profile export or import cannot safely complete."""


@dataclass(frozen=True)
class TransferManifest:
    format_version: int
    atlas_version: str
    exported_at: str
    source_platform: str
    includes_vault_key: bool
    includes_keys_env: bool
    includes_database: bool
    excluded: tuple[str, ...]
    files: tuple[str, ...]


@dataclass(frozen=True)
class ExportResult:
    archive: Path
    manifest: TransferManifest
    vault_key_source: str | None


@dataclass(frozen=True)
class ImportResult:
    target: Path
    manifest: TransferManifest
    vault_warning: str | None


def _atlas_version() -> str:
    try:
        return package_version("atlas")
    except PackageNotFoundError:
        return "unknown"


def _resolve_vault_key(source: Path) -> tuple[str | None, str | None]:
    file_val = key_file.values((tokens.VAULT_KEY_NAME,), path=source / "keys.env").get(
        tokens.VAULT_KEY_NAME, ""
    )
    if file_val.strip():
        return file_val.strip(), "key_file"
    env_val = os.environ.get(tokens.VAULT_KEY_NAME, "").strip()
    if env_val:
        return env_val, "env"
    with paths.profile_at(source):
        os_key = key_file.os_keychain_vault_key()
    if os_key is not None:
        return os_key[0], os_key[1]
    return None, None


def _profile_holds_sealed(home: Path, *, immutable: bool = False) -> bool:
    db_path = home / "atlas.db"
    if db_path.is_file():
        suffix = "?mode=ro&immutable=1" if immutable else "?mode=ro"
        with (
            suppress(sqlite3.Error),
            closing(sqlite3.connect(db_path.resolve().as_uri() + suffix, uri=True)) as conn,
        ):
            if vault.holds_sealed(conn):
                return True
    with paths.profile_at(home):
        return bool(tokens.sealed_files())


def _vault_opens_profile(home: Path, raw_key: str | None, *, immutable: bool = False) -> bool:
    server_key = tokens.vault_key_bytes(raw_key) if raw_key else None
    if server_key is None:
        return False
    db_path = home / "atlas.db"
    if db_path.is_file():
        suffix = "?mode=ro&immutable=1" if immutable else "?mode=ro"
        with (
            suppress(sqlite3.Error),
            closing(sqlite3.connect(db_path.resolve().as_uri() + suffix, uri=True)) as conn,
        ):
            if vault.holds_sealed(conn):
                return vault.opens_with(conn, server_key)
    with paths.profile_at(home):
        sealed = tokens.sealed_files()
        return not sealed or any(tokens.opens_with(path, server_key) for path in sealed)


def _rewrite_keys_env(raw: bytes, *, vault_key: str | None, include_vault_key: bool) -> bytes:
    kept: list[bytes] = []
    for line in raw.splitlines(keepends=True):
        stripped = line.decode("utf-8", errors="replace").strip()
        if stripped.startswith("export "):
            stripped = stripped[7:].lstrip()
        if stripped.startswith(f"{tokens.VAULT_KEY_NAME}="):
            continue
        kept.append(line)
    if include_vault_key and vault_key:
        if kept and not kept[-1].endswith(b"\n"):
            kept[-1] += b"\n"
        kept.append(f"{tokens.VAULT_KEY_NAME}={vault_key}\n".encode())
    return b"".join(kept)


def _snapshot_database(source_db: Path, dest_db: Path) -> None:
    try:
        with (
            closing(sqlite3.connect(str(source_db), timeout=10.0)) as src,
            closing(sqlite3.connect(str(dest_db))) as dst,
        ):
            src.backup(dst)
    except sqlite3.Error as exc:
        raise TransferError(f"Could not back up {source_db}: {exc}") from exc


def _should_skip_file(rel: PurePosixPath) -> bool:
    if not rel.parts:
        return True
    if rel.parts[0] in EXCLUDED_TOP_LEVEL:
        return True
    return rel.name.endswith(".lock")


def _file_mode(rel: PurePosixPath) -> int:
    if rel.parts[0] == "credentials" or rel.as_posix() == "keys.env":
        return 0o600
    return 0o644


def _add_bytes(tar: tarfile.TarFile, arcname: str, data: bytes, mode: int) -> None:
    info = tarfile.TarInfo(arcname)
    info.size = len(data)
    info.mode = mode
    tar.addfile(info, io.BytesIO(data))


def _collect_profile_files(source: Path) -> list[tuple[PurePosixPath, Path]]:
    entries: list[tuple[PurePosixPath, Path]] = []
    for root, dirs, filenames in os.walk(source, followlinks=False):
        root_path = Path(root)
        rel_root = PurePosixPath(*root_path.relative_to(source).parts)
        dirs[:] = sorted(
            d
            for d in dirs
            if not (root_path / d).is_symlink() and not _should_skip_file(rel_root / d)
        )
        for name in sorted(filenames):
            full = root_path / name
            if full.is_symlink() or not full.is_file():
                continue
            rel = rel_root / name
            if not _should_skip_file(rel):
                entries.append((rel, full))
    return entries


def _write_archive(
    archive: Path,
    *,
    db_snapshot: Path | None,
    keys_bytes: bytes,
    entries: list[tuple[PurePosixPath, Path]],
    manifest: TransferManifest,
) -> None:
    archive.parent.mkdir(parents=True, exist_ok=True)
    fd, staged_name = tempfile.mkstemp(
        dir=archive.parent, prefix=".atlas-export-", suffix=".tar.gz"
    )
    staged = Path(staged_name)
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        os.close(fd)
        with tarfile.open(staged, "w:gz") as tar:
            _add_bytes(
                tar,
                "manifest.json",
                (json.dumps(asdict(manifest), indent=2) + "\n").encode("utf-8"),
                0o644,
            )
            if db_snapshot is not None:
                info = tar.gettarinfo(str(db_snapshot), arcname="profile/atlas.db")
                info.mode = 0o600
                with db_snapshot.open("rb") as fh:
                    tar.addfile(info, fh)
            if keys_bytes:
                _add_bytes(tar, "profile/keys.env", keys_bytes, 0o600)
            for rel, full in entries:
                info = tar.gettarinfo(str(full), arcname=f"profile/{rel.as_posix()}")
                info.mode = _file_mode(rel)
                with full.open("rb") as fh:
                    tar.addfile(info, fh)
        os.replace(staged, archive)
    except BaseException:
        staged.unlink(missing_ok=True)
        raise


def export_profile(
    source: Path,
    archive: Path,
    *,
    include_vault_key: bool = True,
    force: bool = False,
    now: datetime,
) -> ExportResult:
    """Export an Atlas profile at `source` to a portable `.tar.gz` archive."""
    if not source.is_dir():
        raise TransferError(f"Atlas profile folder does not exist: {source}")
    if archive.exists() and not force:
        raise TransferError(f"Output file already exists: {archive}. Pass --force to overwrite.")

    vault_key, vault_source = _resolve_vault_key(source)
    has_sealed = _profile_holds_sealed(source)
    if include_vault_key and has_sealed and not vault_key:
        raise TransferError(
            "This profile holds sealed Vault items or sign-ins, but ATLAS_VAULT_KEY could not be"
            " read. Unlock your OS keychain or set ATLAS_VAULT_KEY, or pass --no-vault-key to"
            " export without the key."
        )

    raw_keys = (source / "keys.env").read_bytes() if (source / "keys.env").is_file() else b""
    keys_bytes = _rewrite_keys_env(
        raw_keys, vault_key=vault_key, include_vault_key=include_vault_key
    )
    entries = _collect_profile_files(source)
    source_db = source / "atlas.db"
    has_db = source_db.is_file()

    archived_names: list[str] = []
    if has_db:
        archived_names.append("profile/atlas.db")
    if keys_bytes:
        archived_names.append("profile/keys.env")
    archived_names.extend(f"profile/{rel.as_posix()}" for rel, _ in entries)

    manifest = TransferManifest(
        format_version=FORMAT_VERSION,
        atlas_version=_atlas_version(),
        exported_at=now.isoformat().replace("+00:00", "Z"),
        source_platform=sys.platform,
        includes_vault_key=bool(include_vault_key and vault_key),
        includes_keys_env=bool(keys_bytes),
        includes_database=has_db,
        excluded=tuple(sorted(EXCLUDED_TOP_LEVEL)),
        files=tuple(archived_names),
    )

    with tempfile.TemporaryDirectory(prefix="atlas-export-db-") as tmp_dir:
        db_snapshot = Path(tmp_dir) / "atlas.db" if has_db else None
        if db_snapshot is not None:
            _snapshot_database(source_db, db_snapshot)
        _write_archive(
            archive,
            db_snapshot=db_snapshot,
            keys_bytes=keys_bytes,
            entries=entries,
            manifest=manifest,
        )

    return ExportResult(
        archive=archive,
        manifest=manifest,
        vault_key_source=vault_source if manifest.includes_vault_key else None,
    )


def _validate_member(member: tarfile.TarInfo) -> PurePosixPath | None:
    if member.name == "manifest.json":
        if not member.isfile():
            raise TransferError("Archive manifest.json is not a regular file.")
        return None
    if not (member.isfile() or member.isdir()):
        raise TransferError(f"Archive contains unsupported entry type: {member.name}")
    raw_path = PurePosixPath(member.name)
    if (
        raw_path.is_absolute()
        or ".." in raw_path.parts
        or "\\" in member.name
        or not raw_path.parts
        or raw_path.parts[0] != "profile"
    ):
        raise TransferError(f"Archive contains unsafe path: {member.name}")
    relative = PurePosixPath(*raw_path.parts[1:])
    if any(":" in part for part in relative.parts):
        raise TransferError(f"Archive contains unsafe path: {member.name}")
    return relative


def _parse_manifest(tar: tarfile.TarFile) -> TransferManifest:
    try:
        member = tar.getmember("manifest.json")
    except KeyError as exc:
        raise TransferError("Archive is missing manifest.json.") from exc
    extracted = tar.extractfile(member)
    if extracted is None:
        raise TransferError("Archive manifest.json could not be read.")
    try:
        data: object = json.loads(extracted.read().decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise TransferError(f"Archive manifest.json is invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise TransferError("Archive manifest.json must be a JSON object.")
    fields = cast(dict[str, object], data)
    if fields.get("format_version") != FORMAT_VERSION:
        raise TransferError(f"Unsupported backup format version: {fields.get('format_version')}")
    return TransferManifest(
        format_version=FORMAT_VERSION,
        atlas_version=str(fields.get("atlas_version", "unknown")),
        exported_at=str(fields.get("exported_at", "")),
        source_platform=str(fields.get("source_platform", "unknown")),
        includes_vault_key=bool(fields.get("includes_vault_key", False)),
        includes_keys_env=bool(fields.get("includes_keys_env", False)),
        includes_database=bool(fields.get("includes_database", False)),
        excluded=tuple(str(x) for x in cast(list[object], fields.get("excluded", []))),
        files=tuple(str(x) for x in cast(list[object], fields.get("files", []))),
    )


def _verify_sqlite(db_path: Path) -> None:
    try:
        uri = db_path.resolve().as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as conn:
            row = conn.execute("PRAGMA quick_check").fetchone()
    except sqlite3.Error as exc:
        raise TransferError(f"Imported database failed integrity check: {exc}") from exc
    if row is None or row[0] != "ok":
        raise TransferError(f"Imported database failed integrity check: {row}")


def _seal_profile_permissions(home: Path) -> None:
    if sys.platform == "win32":
        return
    with suppress(OSError):
        os.chmod(home, 0o700)
    keys = home / "keys.env"
    if keys.is_file():
        with suppress(OSError):
            os.chmod(keys, 0o600)
    creds = home / "credentials"
    if creds.is_dir():
        with suppress(OSError):
            os.chmod(creds, 0o700)
        for item in creds.rglob("*"):
            with suppress(OSError):
                os.chmod(item, 0o700 if item.is_dir() else 0o600)


def _extract_to_staging(tar: tarfile.TarFile, staging: Path) -> None:
    members = tar.getmembers()
    validated: list[tuple[tarfile.TarInfo, PurePosixPath]] = []
    for member in members:
        rel = _validate_member(member)
        if rel is not None and rel.parts:
            validated.append((member, rel))
    for member, rel in validated:
        dest = staging.joinpath(*rel.parts)
        if member.isdir():
            dest.mkdir(parents=True, exist_ok=True)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        extracted = tar.extractfile(member)
        if extracted is not None:
            dest.write_bytes(extracted.read())


def _install_staged_profile(staging: Path, target: Path) -> None:
    if not target.exists():
        os.replace(staging, target)
        _seal_profile_permissions(target)
        return
    for stale in _STALE_TARGET_FILES:
        (target / stale).unlink(missing_ok=True)
    for item in staging.iterdir():
        dest = target / item.name
        if dest.is_dir() and not dest.is_symlink():
            shutil.rmtree(dest)
        elif dest.exists() or dest.is_symlink():
            dest.unlink()
        shutil.move(str(item), str(dest))
    shutil.rmtree(staging, ignore_errors=True)
    _seal_profile_permissions(target)


def import_profile(archive: Path, target: Path, *, force: bool = False) -> ImportResult:
    """Import a portable Atlas backup archive into `target` (`ATLAS_HOME`)."""
    if not archive.is_file():
        raise TransferError(f"Backup archive not found: {archive}")
    if (
        target.exists()
        and any((target / name).exists() for name in _EXISTING_MARKERS)
        and not force
    ):
        raise TransferError(
            f"Target profile already has Atlas data: {target}. Pass --force to replace it, or set"
            " ATLAS_HOME to a fresh folder."
        )

    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".atlas-import-", dir=target.parent))
    try:
        try:
            with tarfile.open(archive, "r:gz") as tar:
                manifest = _parse_manifest(tar)
                _extract_to_staging(tar, staging)
        except tarfile.TarError as exc:
            raise TransferError(f"Could not read backup archive {archive}: {exc}") from exc

        staged_db = staging / "atlas.db"
        if staged_db.is_file():
            _verify_sqlite(staged_db)

        vault_warning: str | None = None
        if _profile_holds_sealed(staging, immutable=True):
            staged_key = (
                key_file.values((tokens.VAULT_KEY_NAME,), path=staging / "keys.env").get(
                    tokens.VAULT_KEY_NAME
                )
                or os.environ.get(tokens.VAULT_KEY_NAME, "").strip()
            )
            if not _vault_opens_profile(staging, staged_key, immutable=True):
                vault_warning = (
                    f"This backup holds sealed Vault items or sign-ins, but {tokens.VAULT_KEY_NAME}"
                    f" is missing or does not match. Add {tokens.VAULT_KEY_NAME}=<your key> to"
                    f" {target / 'keys.env'} before starting Atlas."
                )

        _seal_profile_permissions(staging)
        _install_staged_profile(staging, target)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise

    return ImportResult(target=target, manifest=manifest, vault_warning=vault_warning)


def add_export_command(subparsers: "CommandParsers") -> None:
    sub = subparsers.add_parser(
        "export",
        help="export this Atlas profile to a portable backup archive (.tar.gz)",
    )
    sub.add_argument("output", type=Path, help="destination .tar.gz archive path")
    sub.add_argument(
        "--no-vault-key",
        action="store_true",
        help="omit ATLAS_VAULT_KEY from the archive (store the key separately)",
    )
    sub.add_argument(
        "--force",
        action="store_true",
        help="overwrite the destination archive if it already exists",
    )


def add_import_command(subparsers: "CommandParsers") -> None:
    sub = subparsers.add_parser(
        "import",
        help="restore a portable Atlas backup archive (.tar.gz) into ATLAS_HOME",
    )
    sub.add_argument("archive", type=Path, help="source .tar.gz archive path")
    sub.add_argument(
        "--force",
        action="store_true",
        help="replace existing Atlas profile files in ATLAS_HOME",
    )


def run_command(
    args: argparse.Namespace,
    parser: argparse.ArgumentParser,
    clock: Callable[[], datetime] | None = None,
) -> None:
    try:
        if args.command == "export":
            assert clock is not None
            result = export_profile(
                paths.atlas_home(),
                args.output,
                include_vault_key=not args.no_vault_key,
                force=args.force,
                now=clock(),
            )
            key_note = (
                f"Vault key included (from {result.vault_key_source}). Keep this file private."
                if result.manifest.includes_vault_key
                else "Vault key omitted; restore ATLAS_VAULT_KEY separately on the target computer."
            )
            print(
                f"Exported {len(result.manifest.files)} files from {paths.atlas_home()}"
                f" to {result.archive}."
            )
            print(key_note)
            return

        imported = import_profile(args.archive, paths.atlas_home(), force=args.force)
        print(
            f"Imported {len(imported.manifest.files)} files"
            f" (Atlas {imported.manifest.atlas_version}) into {imported.target}."
        )
        if imported.vault_warning:
            print(f"Warning: {imported.vault_warning}", file=sys.stderr)
        print("Next: start or restart Atlas with `atlas service restart` (or `atlas serve`).")
    except TransferError as exc:
        parser.exit(1, f"atlas {args.command}: {exc}\n")
