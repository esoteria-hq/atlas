"""Import memory from ChatGPT, Claude, Grok, or pasted text with diff preview and safety guards."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from atlas.api.contracts.memory_edits import (
    AddableFile,
    MemoryImportCommitItem,
    MemoryImportCommitParams,
    MemoryImportCommitResult,
    MemoryImportItem,
    MemoryImportPreviewParams,
    MemoryImportPreviewResult,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.memory import importer, rep_word
from atlas.memory.credentials import holds_a_credential
from atlas.memory.store import KeptOut, MemoryRefused, read_lines
from atlas.memory.threats import first_threat_message
from atlas.pci_scrub import holds_pci, strip_invisible
from atlas.store import rolodex_forgotten, vault
from atlas.store import rolodex_pages as pages

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

logger = logging.getLogger(__name__)


def _is_forgotten(connection: RpcConnection, text: str) -> bool:
    return bool(rolodex_forgotten.topics_in(connection.database, text)) or bool(
        rolodex_forgotten.named_in(connection.database, text, ())
    )


async def import_preview(
    connection: RpcConnection, params: MemoryImportPreviewParams
) -> MemoryImportPreviewResult:
    parsed = importer.parse_import(
        params.raw_text, is_forgotten=lambda line: _is_forgotten(connection, line)
    )
    items = [
        MemoryImportItem(
            id=item.id,
            target=item.target,
            text=item.text,
            status=item.status,
            note=item.note,
            person_name=item.person_name,
            obfuscated_secret=item.obfuscated_secret,
        )
        for item in parsed
    ]
    ready = sum(1 for item in items if item.status == "ready")
    protected = sum(1 for item in items if item.status in ("scrubbed", "forgotten", "threat"))
    return MemoryImportPreviewResult(items=items, ready_count=ready, protected_count=protected)


def _add_rolodex_person(*, name: str, note: str, source: str, now: float) -> bool:
    clean_name = strip_invisible(name).strip()
    slug = "".join(ch if ch.isalnum() else "-" for ch in clean_name.casefold()).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    if not clean_name or not slug:
        return False
    path = f"people/{slug}.md"
    if pages.read(path) is not None:
        return False
    day = pages.edit_day(now).isoformat()
    safe_name = clean_name.replace('"', "'")
    body = (
        f'---\nkind: person\nname: "{safe_name}"\nrelationship: unsure\nupdated: {day}\n---\n\n'
        f"# {clean_name}\n\n## Notes\n- {note} (imported from {source})\n"
    )
    try:
        pages.write(
            [pages.Change(path, body, None)],
            by="user",
            why=f"Imported {clean_name} from {source}",
            from_code=True,
        )
    except pages.Refused as error:
        logger.debug("memory import: skipped rolodex page %s (%s)", path, error)
        return False
    return True


@dataclass
class _StagedCommit:
    buckets: dict[AddableFile, list[str]]
    rolodex: list[tuple[str, str]]
    skipped_forgotten: int = 0
    skipped_secret: int = 0
    skipped_duplicate: int = 0


def _stage_commit_items(
    connection: RpcConnection,
    items: list[MemoryImportCommitItem],
    kept_out: KeptOut,
) -> _StagedCommit:
    existing = {
        importer.norm_dedupe(line.text)
        for target in ("user", "memory")
        for line in read_lines(target) or ()
    }
    staged = _StagedCommit(
        buckets={"about": [], "context": [], "preferences": [], "business": []},
        rolodex=[],
    )
    for item in items[: importer.MAX_IMPORT_ITEMS]:
        raw = item.text.strip()
        if not raw:
            continue
        if (
            "[REDACTED]" in raw
            or holds_a_credential(raw)
            or holds_pci(raw)
            or first_threat_message(raw)
        ):
            staged.skipped_secret += 1
            continue
        clean = strip_invisible(raw)
        if _is_forgotten(connection, clean):
            staged.skipped_forgotten += 1
            continue
        if kept_out([clean]) is not None:
            staged.skipped_secret += 1
            continue
        if item.target == "rolodex" and item.person_name:
            staged.rolodex.append((item.person_name, clean))
            continue
        key = importer.norm_dedupe(clean)
        if key in existing:
            staged.skipped_duplicate += 1
            continue
        existing.add(key)
        file_key: AddableFile = item.target if item.target != "rolodex" else "business"
        staged.buckets[file_key].append(clean)
    return staged


async def import_commit(
    connection: RpcConnection, params: MemoryImportCommitParams
) -> MemoryImportCommitResult:
    at = datetime.fromtimestamp(connection.now(), UTC)

    def kept_out(written: list[str]):
        return vault.memory_refusal(connection.database, written)

    staged = _stage_commit_items(connection, params.items, kept_out)
    imported = 0
    for file_key, lines in staged.buckets.items():
        if not lines:
            continue
        try:
            if rep_word.add_lines(file_key, lines, at=at, kept_out=kept_out):
                imported += len(lines)
            else:
                staged.skipped_duplicate += len(lines)
        except MemoryRefused as error:
            if error.refusal in ("credential", "inTheVault", "vaultShut", "blocked"):
                staged.skipped_secret += len(lines)
                continue
            raise RpcError(RpcErrorCode.INVALID_PARAMS, error.refusal) from error

    rolodex_added = 0
    for person_name, note in staged.rolodex:
        if _add_rolodex_person(
            name=person_name, note=note, source=params.source, now=connection.now()
        ):
            rolodex_added += 1
            imported += 1
        else:
            staged.skipped_duplicate += 1

    return MemoryImportCommitResult(
        imported=imported,
        skipped_forgotten=staged.skipped_forgotten,
        skipped_secret=staged.skipped_secret,
        skipped_duplicate=staged.skipped_duplicate,
        rolodex_added=rolodex_added,
    )


MEMORY_IMPORT_ANSWERS = (
    rpc(
        "memory.import_preview",
        import_preview,
        "Parse and scrub a ChatGPT, Claude, Grok, or pasted memory export for review.",
    ),
    rpc(
        "memory.import_commit",
        import_commit,
        "Commit user-approved imported memory items with forget and PCI guards.",
    ),
)
