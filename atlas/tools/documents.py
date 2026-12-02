"""Direct document generation, rendered inspection and immutable task-result publication. A
document starts from a loaded skill's template or any file in the file shape, which never changes
itself: what is made is always a new published file, and a spreadsheet, document or deck whose
checks passed is also placed as a Drive file when the user asked for it in their drive
(`save_to_drive`, `drive_files.place_published`). An edit from a
published file whose Google Drive file or OneDrive Excel workbook is still in the rep's drive, made
by other work, points to editing that file in place instead (`drive_follow_ups.before_edit`); one
whose OneDrive Word or PowerPoint Drive file is, under the same name, starts from that file as it
is now and, once its new file is published, replaces its content (`drive_replacing`)."""

import asyncio
import base64
import difflib
import hashlib
import io
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, cast

import docx
from docx.parts.image import ImagePart
from pydantic import ValidationError

from atlas.connections import file_sources
from atlas.connections.reach import NotConnected
from atlas.document_models import Block, DocumentSpec, Generated
from atlas.integrations import cloud_computer_files, document_runtime
from atlas.integrations.cloud_computer import CloudComputerError, NoAnswer
from atlas.integrations.errors import ProviderError
from atlas.skills.catalog import read_member, resolve
from atlas.store import (
    document_checks,
    document_sources,
    document_summaries,
    drive_files,
    published_files,
    routines,
    tasks,
)
from atlas.store.published_files import PublishedFile
from atlas.tools import skill_sources
from atlas.tools.arguments import text
from atlas.tools.chat_pictures import kept_with, slide_pictures
from atlas.tools.cloud_computer_asks import Stopped, ask_whole_cloud_computer, or_stop
from atlas.tools.document_looks import checks_said, inspect_images, layouts_said
from atlas.tools.document_summaries import SUMMARY
from atlas.tools.drive_files import DRIVE_ACCOUNT, GOOGLE_FORMAT, SAVE_TO_DRIVE, place_published
from atlas.tools.drive_follow_ups import Looked, before_edit, said_gone
from atlas.tools.drive_replacing import Current, current_version, replace_published
from atlas.tools.file_shape import file_bytes
from atlas.tools.registry import Effects, JsonObject, ToolContext, register, tool_error


def guard(context: ToolContext) -> None:
    if (
        not context.task
        or (context.stopped and context.stopped.is_set())
        or not tasks.owned(context.database, context.task, now=context.clock().timestamp())
    ):
        raise ValueError("This task no longer owns its execution.")
    if context.authority_guard:
        context.authority_guard()


async def source_bytes(source: dict[str, str] | None, context: ToolContext) -> bytes:
    """The bytes of the file `source` names: a loaded skill's template (`skill`, `file_path`) or
    any file in the file shape (`{id}`, as calls made before it named a published file, still
    does); its name is set on `source` for the worker. Raises ValueError and Stopped."""
    if not source:
        return b""
    if name := source.get("skill"):
        await skill_sources.refresh(context)
        skill = resolve(name, context.offered, extra_roots=context.skill_roots)
        source["name"] = Path(source.get("file_path", "")).name
        return read_member(skill.directory, source.get("file_path", ""))
    if "id" in source and "published_id" not in source:
        source["published_id"] = source.pop("id")
    try:
        found = await file_bytes(source, context)
    except file_sources.Refused as refused:
        raise ValueError(str(refused)) from refused
    source["name"] = found.name
    return found.content


# The arguments that say where the file goes, or what Atlas says of it, not what it is.
_NOT_THE_FILE = frozenset({"save_to_drive", "drive_account", "google_format", "summary"})


def _checked(args: JsonObject, context: ToolContext) -> DocumentSpec:
    """The document asked for, its name safe and any overwrite one Atlas makes. Raises
    ValidationError and ValueError."""
    spec = DocumentSpec.model_validate({k: v for k, v in args.items() if k not in _NOT_THE_FILE})
    if Path(spec.name).name != spec.name or "\\" in spec.name:
        raise ValueError("Choose a safe output filename.")
    if spec.overwrite and (
        spec.mode != "edit"
        or not spec.source
        or not spec.source.get("path")
        or Path(spec.name).suffix.lower()
        not in {
            ".txt",
            ".md",
            ".markdown",
            ".csv",
            ".tsv",
            ".json",
            ".yaml",
            ".yml",
            ".html",
            ".xml",
        }
        or Path(spec.source["path"]).suffix.lower() != Path(spec.name).suffix.lower()
    ):
        raise ValueError(
            "overwrite is only for a text file on the cloud computer. To change a document "
            "you made, create it again under the same name without overwrite: it becomes "
            "that file's newest version."
        )
    if spec.storyboard and args.get("save_to_drive") is True:
        raise ValueError(
            "A storyboard is a plan for the user to approve, which stays in Atlas: write the "
            "deck itself, without storyboard, to put it in their drive."
        )
    return spec


async def _started(
    spec: DocumentSpec, context: ToolContext, current: Current | None, *, from_current: bool
) -> bytes:
    """What the document starts from: `current`, the Drive file as it is now, else its source."""
    if current is None or not from_current:
        return await source_bytes(spec.source, context)
    if spec.source is not None:
        spec.source["name"] = current.published.name
    return current.content


async def create(
    args: JsonObject,
    context: ToolContext,
    current: Current | None = None,
    looked: Looked | None = None,
) -> str:
    """`WriteDocument`, and `WriteDocument`'s new file: with `current`, a follow-up started from
    a OneDrive Word or PowerPoint Drive file as it is now, whose content it replaces once it is
    published (`drive_replacing.replace_published`, which removes it again when nothing was
    replaced); `looked`, the Drive file `WriteDocument` already looked for in the drive."""
    try:
        spec = _checked(args, context)
        guard(context)
        from_current = current is not None
        weekly = None
        if current is None and args.get("save_to_drive") is True:
            weekly = await _weekly(spec, context)
            if isinstance(weekly, _Carried):
                current, spec = weekly.current, weekly.spec
        source = await _started(spec, context, current, from_current=from_current)
        pictures = await slide_pictures(spec, context)
        result = await or_stop(context, document_runtime.generate(spec, source, pictures))
        storyboard = spec.storyboard or _a_storyboard_inspected(spec, context)
        await or_stop(context, inspect_images(result, context, spec.name, storyboard=storyboard))
        guard(context)
        if spec.mode == "inspect":
            return _inspected(spec, result)
        content = base64.b64decode(result.content, validate=True)
        overwritten = await _overwritten(spec, content, source, context)
        file = _published(spec, content, result, context, pictures)
        document_summaries.keep(context.database, file.id, text(args, "summary"))
        if isinstance(weekly, _LeftAlone):
            # Placing it would put a renamed copy beside the user's file (OneDrive renames).
            placed: JsonObject = {"drive_message": weekly.said}
        elif current:
            placed = await replace_published(context, current, file, result.verification, content)
        else:
            placed = await place_published(
                context,
                file,
                checks=result.verification,
                to_drive=args.get("save_to_drive") is True,
                account=text(args, "drive_account"),
                looked=looked,
                native=args.get("google_format") is True,
            )
        return json.dumps(
            {
                "file": asdict(file),
                "overwritten": overwritten,
                "verification": result.verification.model_dump(),
                "message": f"Saved {file.name} for download." + checks_said(result.verification),
                **layouts_said(result),
                **placed,
            }
        )
    except NoAnswer as error:
        return json.dumps({"error": str(error), "uncertain": True})
    except (
        ValidationError,
        ValueError,
        OSError,
        Stopped,
        NotConnected,
        ProviderError,
        CloudComputerError,
    ) as error:
        return tool_error(str(error) or "The user stopped this task.")


def _a_storyboard_inspected(spec: DocumentSpec, context: ToolContext) -> bool:
    """Whether an inspection reads a storyboard Atlas made, which its checks never fail for its
    plan lines, as CheckDocument's don't: the deck's builder inspects it for its layouts."""
    published = (spec.source or {}).get("published_id") if spec.mode == "inspect" else None
    kept = document_sources.of(context.database, published) if published else None
    return bool(kept and kept.get("storyboard"))


def _inspected(spec: DocumentSpec, result: Generated) -> str:
    """An inspection's result: what its pages showed and a deck's layouts. It publishes nothing:
    published, the user's template became a file Atlas made, which any other chat found and read
    (SearchPublishedFiles, CheckDocument)."""
    return json.dumps(
        {
            "inspected": spec.name,
            "verification": result.verification.model_dump(),
            "message": f"Looked at {spec.name}; nothing was saved, and the file is unchanged.",
            **layouts_said(result),
        },
        ensure_ascii=False,
    )


async def _overwritten(
    spec: DocumentSpec, content: bytes, source: bytes, context: ToolContext
) -> dict[str, Any] | None:
    """`content` written over the cloud computer's text file `spec` overwrites, only while that
    file is still `source`: what was written. None when `spec` overwrites nothing."""
    if not spec.overwrite:
        return None
    assert spec.source is not None
    path = spec.source["path"]
    written = await ask_whole_cloud_computer(
        context,
        lambda computer, asker: cloud_computer_files.write_file(
            computer,
            path,
            content.decode("utf-8"),
            asker,
            expected_digest=hashlib.sha256(source).hexdigest(),
        ),
    )
    guard(context)
    return asdict(written)


def _published(
    spec: DocumentSpec,
    content: bytes,
    result: Generated,
    context: ToolContext,
    pictures: dict[int, bytes],
) -> PublishedFile:
    """`content` as the task's new published file, its source (for a file Atlas made, a deck's
    slide pictures kept with it) and its checks with their preview kept beside it."""
    task = context.task
    assert task is not None
    file = published_files.publish(
        context.database,
        task_id=task.id,
        session_id=task.session_id,
        name=spec.name,
        content=content,
        digest=hashlib.sha256(content).hexdigest(),
        now=context.clock().timestamp(),
    )
    if spec.mode == "create":
        kept = kept_with(file, kept_source(spec, file.id), pictures, context)
        document_sources.keep(context.database, file.id, kept)
    try:
        document_checks.save(
            context.database,
            file.id,
            result.verification.model_dump_json(),
            base64.b64decode(result.preview, validate=True),
        )
    except (OSError, ValueError) as error:
        result.verification.warnings.append("Preview could not be retained: " + str(error))
        document_checks.save(context.database, file.id, result.verification.model_dump_json())
    return file


# What of a document's request is its source: the content it is built from and the template it
# starts from, never how it was asked for (mode, overwrite, replacements, the drive).
_BUILT_FROM = ("title", "blocks", "sheets", "slides", "content", "font_size", "storyboard")


@dataclass(frozen=True)
class _Carried:
    """A weekly rebuild that replaces the user's Word file: `current`, that file as it is now, and
    `spec`, the new content with the user's edits since carried in."""

    current: Current
    spec: DocumentSpec


@dataclass(frozen=True)
class _LeftAlone:
    """A weekly rebuild that leaves the user's Word file alone because their changes cannot be
    carried safely: `said`, the drive's part of the result."""

    said: str


async def _weekly(spec: DocumentSpec, context: ToolContext) -> _Carried | _LeftAlone | None:
    """A routine making again the Word file it made before in the user's OneDrive: that file as
    it is now, and the new content with the user's edits since carried in (lines they added kept,
    lines they deleted not brought back, their wording kept), to replace it in place under its
    revision check (.scratch/files-and-documents/issues/14). Leave that file alone when their
    changes cannot be carried safely; the new version stays in Atlas. Private copies from a
    refused rebuild do not replace the last placed version as the merge base. None otherwise."""
    task = context.task
    if spec.mode != "create" or Path(spec.name).suffix.lower() != ".docx" or task is None:
        return None
    routine = routines.of_task(context.database, tasks.root(context.database, task).id)
    if routine is None:
        return None
    earlier = next(
        (
            made.file
            for made in published_files.made_by_routines(context.database, placed_only=True)
            if made.routine_id == routine.id
            and made.file.name == spec.name
            and made.file.task_id != task.id
        ),
        None,
    )
    placed = drive_files.find(context.database, earlier.id) if earlier else None
    kept = document_sources.of(context.database, earlier.id) if earlier else None
    if earlier is None or placed is None or placed.provider != "microsoft" or kept is None:
        return None
    current = await current_version(context, earlier, placed)
    if isinstance(current, str):
        return _LeftAlone(current + " The new version stays in Atlas; no copy was saved to Drive.")
    try:
        base = await asyncio.to_thread(_words, published_files.whole(context.database, earlier))
        theirs = await asyncio.to_thread(_words, current.content)
    except Exception:  # noqa: BLE001 - a file python-docx can't read is one Atlas can't merge
        return _LeftAlone(
            "Atlas couldn't read the user's current Word file safely, so left it unchanged."
            " The new version stays in Atlas; no copy was saved to Drive."
        )
    if theirs.tables > base.tables or theirs.pictures > base.pictures:
        return _LeftAlone(
            f"The user added a table or picture to the {placed.app} file {earlier.name} in"
            " their OneDrive since Atlas last made it, which this version can't carry, so Atlas"
            " left that file as it is and didn't put this version in their drive. It stays in"
            " Atlas: the user opens it from its file card, and Download saves it to their Mac."
            " Say so once."
        )
    if theirs.tables_xml != base.tables_xml or theirs.pictures_content != base.pictures_content:
        return _LeftAlone(
            "The user changed a table or picture, which this rebuild can't safely carry, so"
            " Atlas left their file unchanged. The new version stays in Atlas; no copy was"
            " saved to Drive."
        )
    try:
        blocks = carried_edits(
            base.lines, theirs.lines, [block.model_dump() for block in spec.blocks]
        )
    except ValueError:
        return _LeftAlone(
            "Atlas couldn't safely carry the user's edits into the rebuilt document because"
            " the same text changed in both versions, so Atlas left that file as it is and"
            " didn't put this version in their drive. It stays in Atlas. Say so once."
        )
    return _Carried(
        current, spec.model_copy(update={"blocks": [Block.model_validate(b) for b in blocks]})
    )


@dataclass(frozen=True)
class _Words:
    """A Word file as a weekly rebuild compares it: its paragraphs' words, a heading's too (never
    a table's), blank ones left out; and how many tables and pictures it holds."""

    lines: list[str]
    tables: int
    pictures: int
    tables_xml: tuple[str, ...]
    pictures_content: tuple[str, ...]


def _words(content: bytes) -> _Words:
    document = docx.Document(io.BytesIO(content))
    body = cast(Any, document.element).body
    package = document.part.package
    assert package is not None
    return _Words(
        [p.text.strip() for p in document.paragraphs if p.text.strip()],
        len(cast(list[Any], body.xpath(".//w:tbl"))),
        len(cast(list[Any], body.xpath(".//w:drawing | .//w:pict"))),
        tuple(str(each.xml) for each in cast(list[Any], body.xpath(".//w:tbl"))),
        tuple(str(each.xml) for each in cast(list[Any], body.xpath(".//w:drawing | .//w:pict")))
        + tuple(
            sorted(
                hashlib.sha256(part.blob).hexdigest()
                for part in package.parts
                if isinstance(part, ImagePart)
            )
        ),
    )


# The blocks a user's edit to a line is carried into: a table, a picture or a page break has no
# line of its own.
_WORDED = frozenset({"paragraph", "heading"})


def carried_edits(
    base: list[str], theirs: list[str], ours: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """`ours` (the new blocks) with the user's edits from `base` (what Atlas made last) to
    `theirs` (the file as the user left it), each read as its paragraphs' words, carried into
    the paragraphs and headings: a line they reworded takes their words, a line they added goes
    after the line it followed, a line they deleted is left out. Raise ValueError when a changed
    paragraph no longer has its old words in the rebuilt source, so a merge would be ambiguous."""
    merged = [dict(block) for block in ours]

    def at(text: str) -> int | None:
        return next(
            (
                i
                for i, block in enumerate(merged)
                if block.get("kind", "paragraph") in _WORDED and block.get("text") == text
            ),
            None,
        )

    matcher = difflib.SequenceMatcher(None, base, theirs, autojunk=False)
    for kind, i1, i2, j1, j2 in reversed(matcher.get_opcodes()):
        if kind == "equal":
            continue
        gone, added = base[i1:i2], theirs[j1:j2]
        if any(at(old) is None for old in gone):
            raise ValueError("The rebuilt text no longer identifies the user's edited paragraph.")
        reworded = list(zip(gone, added, strict=False)) if kind == "replace" else []
        for old, new in reworded:
            if (index := at(old)) is not None:
                merged[index] = {**merged[index], "text": new}
        for old in gone[len(reworded) :]:
            if (index := at(old)) is not None:
                del merged[index]
        extra = added[len(reworded) :]
        if extra:
            anchor = theirs[j1 + len(reworded) - 1] if reworded else (base[i1 - 1] if i1 else None)
            found = at(anchor) if anchor is not None else None
            place = found + 1 if found is not None else 0
            merged[place:place] = [{"kind": "paragraph", "text": line} for line in extra]
    return merged


def kept_source(spec: DocumentSpec, made: str) -> dict[str, Any]:
    """The source kept beside the file `made` that Atlas made: its content, and what it started
    from: the skill template, or for a deck built from another deck (the user's template, or its
    own earlier version), the deck `made` itself, whose masters, colours and logos are that
    deck's and which a rebuild empties of its slides. Kept without it, an edit rebuilt the deck
    on python-pptx's blank one. Another file in the file shape is the user's, read as it is when
    used."""
    kept: dict[str, Any] = {
        key: value for key, value in spec.model_dump().items() if key in _BUILT_FROM
    }
    if spec.source and spec.source.get("skill"):
        kept["source"] = {k: v for k, v in spec.source.items() if k in ("skill", "file_path")}
    elif spec.source and Path(spec.name).suffix.lower() == ".pptx":
        kept["source"] = {"published_id": made}
    return kept


def _as_a_deck_rebuilds(kept: dict[str, Any], published: str) -> dict[str, Any]:
    """A kept source as a rebuild starts from it. A deck's starts on the deck `published` itself
    when it kept no start file (one saved before decks kept theirs rebuilt on python-pptx's blank
    deck), and keeps no font size, which a deck refuses (every file kept 11 then)."""
    if not kept.get("slides"):
        return kept
    return {
        "source": {"published_id": published},
        **{key: value for key, value in kept.items() if key != "font_size"},
    }


def _rebuilt(args: JsonObject, kept: dict[str, Any]) -> JsonObject | str:
    """A `WriteDocument` of a file Atlas made, as the request that rebuilds it from its source:
    the content the edit gives replaces the source's, and each replacement changes every place
    in the source's words it is found; one found nowhere says so."""
    given = {k: args[k] for k in _BUILT_FROM if k in args}
    if "sheets" in given:
        given["sheets"] = _merged_sheets(kept.get("sheets") or [], given["sheets"])
    rebuilt: dict[str, Any] = {**kept, **given}
    for old, new in cast(dict[str, str], args.get("replacements") or {}).items():
        changed = _replaced(rebuilt, old, new)
        if changed is None:
            return f"{old!r} isn't in the file's text, so nothing was changed."
        rebuilt = changed
    return {
        **{k: v for k, v in args.items() if k not in (*_BUILT_FROM, "replacements", "source")},
        **rebuilt,
        "mode": "create",
    }


def _merged_sheets(kept: list[Any], given: object) -> list[Any]:
    """A workbook's sheets with the edit's laid over them by name: its cells over the kept ones,
    its rows only when it gives rows; a sheet the source hasn't is added."""
    merged = [dict(cast(dict[str, Any], each)) for each in kept]
    by_name = {sheet.get("name"): sheet for sheet in merged}
    for each in cast(list[Any], given) if isinstance(given, list) else []:
        edit = cast(dict[str, Any], each)
        sheet = by_name.get(edit.get("name"))
        if sheet is None:
            merged.append(dict(edit))
            continue
        sheet["cells"] = {**(sheet.get("cells") or {}), **(edit.get("cells") or {})}
        for key, value in edit.items():
            if key not in ("cells", "rows") or (key == "rows" and value):
                sheet[key] = value
    return merged


# The words a reader sees in a document's source, which a replacement changes: never a
# picture's data, a block's kind or the template's path.
_SHOWN = ("title", "content")
_SHOWN_IN = {
    "blocks": ("text", "rows"),
    "sheets": ("rows", "cells"),
    "slides": ("title", "body", "placeholders", "table", "notes"),
}


def _replaced(source: dict[str, Any], old: str, new: str) -> dict[str, Any] | None:
    """`source` with every `old` in the words it shows made `new`; None when `old` is in none of
    them."""
    found = False

    def words(each: Any) -> Any:
        nonlocal found
        if isinstance(each, str):
            found = found or old in each
            return each.replace(old, new)
        if isinstance(each, list):
            return [words(item) for item in cast(list[Any], each)]
        if isinstance(each, dict):
            return {key: words(item) for key, item in cast(dict[str, Any], each).items()}
        return each

    def shown(item: Any, fields: tuple[str, ...]) -> Any:
        if not isinstance(item, dict):
            return item
        return {k: words(v) if k in fields else v for k, v in cast(dict[str, Any], item).items()}

    changed = cast(dict[str, Any], shown(source, _SHOWN))
    for key, fields in _SHOWN_IN.items():
        if isinstance(changed.get(key), list):
            changed[key] = [shown(each, fields) for each in cast(list[Any], changed[key])]
    return changed if found else None


async def edit(args: JsonObject, context: ToolContext) -> str:
    if not args.get("source"):
        return tool_error("Choose an authorized existing source file.")
    before = await before_edit(context, args.get("source"), text(args, "name"))
    if before.refused is not None:
        return tool_error(before.refused)
    published = cast(JsonObject, args["source"]).get("id") or cast(JsonObject, args["source"]).get(
        "published_id"
    )
    kept = (
        document_sources.of(context.database, str(published))
        if isinstance(published, str) and before.replacing is None
        else None
    )
    if kept is not None:
        # A file Atlas made is rebuilt from its source, never patched
        # (.scratch/files-and-documents/issues/12).
        rebuilt = _rebuilt(args, _as_a_deck_rebuilds(kept, str(published)))
        if isinstance(rebuilt, str):
            return tool_error(rebuilt)
        return said_gone(await create(rebuilt, context, None, before.looked), before.gone)
    current = None
    if before.replacing is not None and before.published is not None:
        current = await current_version(context, before.published, before.replacing)
        if isinstance(current, str):
            return tool_error(current)
    made = await create({**args, "mode": "edit"}, context, current, before.looked)
    return said_gone(made, before.gone)


async def inspect(args: JsonObject, context: ToolContext) -> str:
    try:
        file = published_files.find(context.database, str(args.get("id", "")))
        if file is None:
            raise ValueError("Choose a published document.")
        guard(context)
        content = await source_bytes({"published_id": file.id}, context)
        result = await or_stop(
            context,
            document_runtime.generate(DocumentSpec(name=file.name, mode="inspect"), content),
        )
        source = document_sources.of(context.database, file.id)
        question = str(args.get("question", "")).strip()
        await or_stop(
            context,
            inspect_images(
                result,
                context,
                file.name,
                question,
                storyboard=bool(source and source.get("storyboard")),
            ),
        )
        guard(context)
        # A question's answer is never the file's checks: one about slide 2 failed slides 1 and
        # 3, and the correct deck went to the user marked Unfinished (PR #262's third run).
        if not question:
            document_checks.save(
                context.database,
                file.id,
                result.verification.model_dump_json(),
                base64.b64decode(result.preview),
            )
        return json.dumps(
            {
                "id": file.id,
                "verification": result.verification.model_dump(),
                **layouts_said(result),
                # What document_edit changes and rebuilds from, for a file Atlas made.
                **({"source": source} if source is not None else {}),
            },
            ensure_ascii=False,
        )
    except (ValueError, OSError, Stopped, NotConnected, ProviderError, CloudComputerError) as error:
        return tool_error(str(error) or "The user stopped this task.")


_SOURCE: JsonObject = {
    "type": "object",
    "properties": {
        **file_sources.SHAPE["properties"],
        "skill": {"type": "string", "description": "With file_path: a loaded skill's template."},
        "file_path": {
            "type": "string",
            "description": "The template's path in the skill, such as templates/proposal.docx.",
        },
        "expected_digest": {
            "type": "string",
            "description": "The version of the file to start from, when a result gave it.",
        },
    },
    "description": (
        "The file to start from, which never changes itself: the result is a new file."
        f" {file_sources.ONE_FILE} Or {{skill, file_path}}: a loaded skill's template."
    ),
}
schema = DocumentSpec.model_json_schema()
schema["properties"]["source"] = _SOURCE
schema["properties"]["save_to_drive"] = SAVE_TO_DRIVE
schema["properties"]["drive_account"] = DRIVE_ACCOUNT
schema["properties"]["google_format"] = GOOGLE_FORMAT
schema["properties"]["summary"] = SUMMARY
_ARGUMENTS = {
    "name": "Required. The new file's name with its extension (.pdf, .docx, .xlsx, .pptx, .csv,"
    " .txt, .md or .html), which picks its kind.",
    "title": "The document's title. A PDF or Word file prints it at the top unless its blocks"
    " open with a level-1 heading, which then stands as the title on the page.",
    "blocks": "A PDF's or Word file's content: headings, paragraphs, lists, tables and images in"
    " order.",
    "sheets": "A spreadsheet's sheets: rows of values and formulas, and expected cell values to"
    " check calculations.",
    "slides": "A deck's slides, in order: each on one of the deck's layouts (a deck's result"
    " lists them, each with its placeholders by role and side, such as left heading or right"
    " body, in the order body and placeholders fill them, and whether it has a picture"
    " placeholder), with its title, the text of its placeholders, at most one table or chart in a"
    " body placeholder left empty, at most one picture (a PNG, JPEG, GIF, WebP or HEIC the user"
    " sent in this chat or one Atlas made, by its id) in a layout's picture placeholder, and"
    " speaker notes for its sources.",
    "content": "A CSV, text, Markdown or web page's whole content.",
    "replacements": "For edit: exact text in the source to replace, each with its new text.",
    "overwrite": "For edit: true to change a cloud computer file in place, with its version"
    " checks; leave out for a new copy.",
    "font_size": "A PDF's or Word file's body text size in points; default 11. Leave it out"
    " for a deck, whose text takes its sizes from its layouts.",
    "storyboard": "True for a deck's storyboard, whose slides say in one line what goes in"
    " each placeholder: its look checks the layout, never fails it for that plan text."
    " Never for the deck itself, which a storyboard's one line a placeholder can't"
    " hold.",
    "mode": "create a new file (a skill's template as source starts it); edit a file into a new"
    " copy (source required; the default when source is a file, not a template); inspect a"
    " file's pages and a deck's layouts, publishing nothing; convert a file into another kind,"
    " such as a recalculated XLSX copy.",
}
for _argument, _description in _ARGUMENTS.items():
    schema["properties"][_argument]["description"] = _description


async def write(args: JsonObject, context: ToolContext) -> str:
    """WriteDocument: an edit of an existing file into a new copy (`edit`: mode edit, or a source
    that isn't a skill's template with no mode given), else a new file, an inspection or a
    conversion (`create`), as the create and edit tools it replaced did."""
    source = args.get("source")
    edits = args.get("mode") == "edit" or (
        "mode" not in args and isinstance(source, dict) and "skill" not in source
    )
    if edits:
        return await edit(args, context)
    return await create(args, context)


def _a_new_file(args: JsonObject) -> bool:
    """Whether the call writes a new file in Atlas's own documents (no `overwrite`), Atlas's own
    private work; an overwrite of a file Atlas reaches still goes through the scope check."""
    return args.get("overwrite") in (None, False)


register(
    "WriteDocument",
    {
        "description": (
            "Write a document: create a PDF, Word, Excel, PowerPoint, CSV, text or web page file"
            " directly, without opening apps, or edit any file Atlas can reach into a new"
            " downloadable copy (mode edit, with source). A web page (.html, its whole code as"
            " content) opens as a live preview beside the chat; make one when the user wants a web"
            " page file itself. Supply structured content; source starts it from a skill's template"
            f" or any file Atlas can reach ({file_sources.REACHABLE}). It draws the file's pages"
            " and looks at each: its verification is the file's check, so report its unavailable"
            " checks honestly. For XLSX, prefer this supported path before"
            " custom scripts or package installs. Supply numbers as JSON numbers, not quoted"
            " strings, and formulas as strings beginning with =. Use sheets[].expected for cell"
            " calculation checks. Always include the output extension. Never write formula"
            " caches manually; use mode convert with an XLSX source to make a genuinely"
            " recalculated copy. New header tables get wrapped text, frozen headers, filters"
            " through the first blank row and HTTP source hyperlinks. A spreadsheet, document"
            " or deck also goes into the user's own drive.\n"
            "An edit never changes the file itself: the result is a new file. A Word or"
            " PowerPoint file Atlas made in OneDrive, edited under its own name, is the"
            " exception: its content is replaced, as the result says. Preserve unrelated"
            " content; unsupported edits need a custom helper. Never claim an unsupported"
            " overwrite succeeded. Explicit overwrite supports UTF-8 cloud sources (source.path,"
            " anywhere in the home folder) with version checks.\n"
            "Not for a Canvas (WriteCanvas) or a Notepad page (WriteFile). Returns the file's id,"
            " its name and its verification outcomes."
        ),
        "parameters": schema,
    },
    write,
    makes_file=True,
    namespace="atlas",
    step=("write", "a document"),
    effects=Effects(scope_checked=True, private_work=_a_new_file, acts=True, made_or_sent=True),
)
register(
    "CheckDocument",
    {
        "description": (
            "Render and visually inspect a published document no result has just checked: "
            "WriteDocument's and PublishFile's results already hold the checks of the file they "
            "return. Returns its checks (structure, content, layout and calculation: passed, "
            "failed, unavailable or not applicable), its page count and warnings, and the source "
            "WriteDocument rebuilds from when Atlas made it. Not for changing it: WriteDocument "
            "with mode edit does that."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "id": {
                    "type": "string",
                    "description": "Required. The published document's id.",
                },
                "question": {
                    "type": "string",
                    "description": (
                        "What to look for in its pages, in a few words, naming the slides or"
                        " pages it is about. Its answer is never the file's checks."
                    ),
                },
            },
            "required": ["id"],
        },
    },
    inspect,
    namespace="atlas",
    step=("read", "a document"),
    status="reading",
)
