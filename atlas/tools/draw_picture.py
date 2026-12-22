"""`DrawPicture`: a picture the chat's own model draws in code, whichever model that is
(docs/adr/2026-12-22-every-model-draws-pictures-in-code.md). The model writes one page, the user's
desktop app draws it offscreen (`picture.render`), a side look says what a stranger sees, and the
model fixes it, three looks at most, before the picture is kept as the task's file. The page is kept
beside the picture as its hidden copy, so a later chat changes the same drawing
(docs/adr/2026-12-22-a-claude-atlas-draws-pictures-in-code.md)."""

import asyncio
import base64
import hashlib
import json
import re
import uuid
from collections import OrderedDict
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Literal, cast

from pydantic import BaseModel, Field

from atlas import pictures
from atlas.devices.devices import NotAnswered, Refused
from atlas.image_models import RATIOS, Ratio
from atlas.pictures import Picture
from atlas.store import published_files, tasks, typed_words
from atlas.tools.arguments import text
from atlas.tools.chat_pictures import reached
from atlas.tools.images import picture_name
from atlas.tools.picture_changes import Parts, moved
from atlas.tools.picture_facts import not_given
from atlas.tools.registry import (
    Effects,
    JsonObject,
    LookFailed,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)
from atlas.tools.tool_context import LookUnavailable

# The page's size in CSS pixels for each shape; the picture has twice as many on each side.
_SIZES: dict[Ratio, tuple[int, int]] = {
    "1:1": (1080, 1080),
    "4:3": (1200, 900),
    "3:4": (900, 1200),
    "16:9": (1280, 720),
    "9:16": (720, 1280),
}
# Rounds after the third gained nothing in evals/drawn-pictures, and the critic always finds more.
_LOOKS = 3
_RENDER_TIMEOUT_S = 75.0
_MOST_DRAFTS = 32
_PLACED = re.compile(r"\bpicture:([A-Za-z0-9_-]+)")

NO_DESKTOP = (
    "Pictures are drawn in the Atlas app on the user's computer, and none is connected now. Tell "
    "the user to open Atlas there and ask again, or to pick who makes pictures in Settings › "
    "Models › Image."
)
OLD_DESKTOP = (
    "The Atlas app on the user's computer is too old to draw pictures. Tell the user to update "
    "Atlas there and ask again."
)
_CRITIC = (Path(__file__).parent / "drawn_picture_critic.txt").read_text()


@dataclass
class _Draft:
    """One drawing on its way: its page as the model wrote it, its shape, and its looks so far."""

    session_id: str
    ratio: Ratio
    page: str
    # What the file will be called, by whichever call last named it.
    filename: str | None = None
    # The name of the kept picture this changes, which its next version keeps.
    changes: str | None = None
    # That picture as the user has it, which every draw is measured against.
    before: bytes | None = None
    # The chat it was asked for in, whose words are the user's too, and what the picture already
    # stated that they never gave: they have seen it listed, so it is theirs to take out.
    asked_in: str | None = None
    listed: tuple[str, ...] = ()
    looks: int = 0


class _Parts(BaseModel):
    """The things the page names, on a grid (`contracts.drawn_pictures.PictureParts`)."""

    names: list[str]
    within: list[int]
    columns: int
    rows: int
    runs: list[int]


class _Drawn(BaseModel):
    """What the desktop app drew (`picture.render`'s result)."""

    media_type: Literal["image/png", "image/jpeg"]
    data: str
    errors: list[str]
    cut_off: list[str]
    unfinished: bool
    parts: _Parts | None = None
    # The lines of words it shows; none from an app that doesn't say.
    words: list[str] = Field(default_factory=list)


# Drawings not kept yet, oldest first; one lost to a restart is sent again whole.
_drafts: OrderedDict[str, _Draft] = OrderedDict()


@dataclass(frozen=True)
class DraftShown:
    """A drawing as it last came out, small enough to show while the next is drawn. Once kept it
    stays until the chat draws again, so nothing goes blank before the picture is read."""

    number: int
    jpeg: str
    # The chat's job it belongs to: another job's draws are another picture, counted afresh.
    job: str
    kept: bool = False


# What each chat is drawing, until it is kept: for the user to watch, never the model.
_shown: OrderedDict[str, DraftShown] = OrderedDict()
_SHOWN_SIDE = 900


def draft_of(session_id: str) -> DraftShown | None:
    return _shown.get(session_id)


async def _show(drawn: _Drawn, context: ToolContext) -> None:
    session_id, task = context.session_id, context.run_state.task
    assert task is not None
    job = tasks.root(context.database, task).id
    before = _shown.pop(session_id, None)
    try:
        jpeg = await asyncio.to_thread(pictures.small_jpeg, drawn.data, _SHOWN_SIDE)
    except pictures.Unreadable:
        return
    going_on = before is not None and not before.kept and before.job == job
    _shown[session_id] = DraftShown(before.number + 1 if before and going_on else 1, jpeg, job)
    while len(_shown) > _MOST_DRAFTS:
        _shown.popitem(last=False)


class PictureEdit(BaseModel):
    old_string: str = Field(min_length=1, description="Exact text in the page, found once.")
    new_string: str = Field(description="What takes its place.")


class DrawPictureParams(BaseModel):
    html: str | None = Field(
        default=None,
        description=(
            "The whole page, under 40,000 characters: inline SVG, CSS, canvas 2D or WebGL that "
            "fills its viewport and loads nothing. Name each thing a person could point at with "
            'data-part, in plain words (<g data-part="T-shirt">), so they can click it to change '
            "it. "
            "Put scripts in a block, { … }: top, name and status are taken. If "
            "drawing takes time, set window.drawing to a promise that resolves when done. "
            'src="picture:<file id>" places a picture the user sent here or Atlas made.'
        ),
    )
    drawing: str | None = Field(
        default=None,
        description=(
            "The drawing to change, by the `drawing` a call gave, or a picture drawn earlier by "
            "its published_id. Alone, it answers that drawing's page to edit."
        ),
    )
    edits: list[PictureEdit] | None = Field(
        default=None, max_length=60, description="Changes to that drawing's page, all or none."
    )
    aspect_ratio: Ratio | None = Field(
        default=None,
        description=(
            "The shape the user asked for, else what its use calls for: a story 9:16, a banner, "
            "slide or header 16:9, a poster or cover 3:4; 1:1 otherwise. In CSS pixels 1:1 is "
            "1080x1080, 4:3 1200x900, 3:4 900x1200, 16:9 1280x720, 9:16 720x1280. The kept "
            "picture has twice as many each way."
        ),
    )
    filename: str | None = Field(
        default=None,
        description=(
            "A name for the file, such as spring-dinner.png, with no folder. A changed picture "
            "keeps its own."
        ),
    )
    finish: bool = Field(
        default=False,
        description=(
            "Keep the picture and show it to the user, with any last change in the same call. "
            "This draw isn't looked at."
        ),
    )


async def draw(args: JsonObject, context: ToolContext) -> str:
    if context.run_state.task is None:
        return tool_error("Draw a picture within a task so its file can be kept.")
    found = _draft(args, context)
    if isinstance(found, str):
        return found
    drawing, draft, changed = found
    draft.filename = text(args, "filename") or draft.filename
    finish = args.get("finish") is True
    if not changed and not finish:
        return json.dumps(
            {"drawing": drawing, "aspect_ratio": draft.ratio, "html": draft.page},
            ensure_ascii=False,
        )
    placed = await _with_pictures(draft.page, context)
    drawn = (
        tool_error(placed.why)
        if isinstance(placed, _NoPicture)
        else await _render(placed, draft.ratio, context)
    )
    if isinstance(drawn, str):
        return drawn
    return await _answered(drawing, draft, drawn, context, finish=finish)


async def _answered(
    drawing: str, draft: _Draft, drawn: _Drawn, context: ToolContext, *, finish: bool
) -> str:
    """What the call says of the page as drawn: its faults and, unless it is kept or its looks are
    spent, what fresh eyes saw."""
    said = _faults(drawing, drawn)
    facts = _not_given(draft, drawn, context)
    if added := [line for line in facts if line not in draft.listed]:
        said["facts_to_check"] = {
            "lines": added,
            "note": "Each states a figure, date or address that is nowhere in the user's words. "
            "Take it out, unless you looked it up for them or it follows from what they gave.",
        }
    if draft.before is not None and drawn.parts is not None:
        said["changed"] = await _changed(draft.before, drawn.data, drawn.parts)
    if any(error.startswith("Uncaught") for error in drawn.errors):
        # A script that stopped leaves half a picture or none: not worth a look, or keeping.
        said["message"] = (
            "The page's script stopped, so this was neither looked at nor kept. Fix the error and "
            "draw again."
        )
    elif finish:
        return _keep(drawing, draft, drawn, facts, context)
    elif any(error.startswith("Error: <") for error in drawn.errors):
        # Chromium's words for an SVG value it can't read, such as seed=3/ with no quotes.
        said["message"] = (
            "Some of the SVG couldn't be read, so no look was spent on it. Quote every attribute "
            '(seed="3"), fix the values named and draw again.'
        )
    elif draft.looks >= _LOOKS:
        said["message"] = "No looks are left. Call DrawPicture with this drawing and finish true."
    else:
        await _show(drawn, context)
        draft.looks += 1
        left = _LOOKS - draft.looks
        said["seen"] = await _looked_at(drawn, context)
        said["looks_left"] = left
        said["next"] = (
            "Fix what matters and draw again, or finish."
            if left
            else "Make the last fixes and finish in one call: edits with finish true."
        )
    return json.dumps(said, ensure_ascii=False)


async def _changed(before: bytes, after: str, parts: _Parts) -> JsonObject | str:
    """How much of each part differs from the picture the user has."""
    on_grid = Parts(parts.names, parts.columns, parts.rows, parts.runs)
    try:
        change = await asyncio.to_thread(moved, before, after, on_grid)
    except pictures.Unreadable as error:
        return f"It couldn't be measured: {error}"
    said: JsonObject = {
        "percent_of_each_part": change.percent,
        "note": "How much of each part now differs from the user's picture. A part they didn't ask "
        "to change belongs at 0, but for its shadow or what it uncovers: undo what moved it.",
    }
    if change.thin:
        said["thin_parts_that_differ"] = change.thin
        said["thin_note"] = "Too thin to tell from what is behind them, which may be what changed."
    return said


def _not_given(draft: _Draft, drawn: _Drawn, context: ToolContext) -> list[str]:
    """The lines of the picture that state something the user never said: not in this chat, in
    what they asked of this task, nor in the chat the picture this changes was asked for in. One
    already listed stays so while it shows, since asking for it to go is no way of giving it."""
    chats = [context.session_id, draft.asked_in]
    said: list[str] = []
    if (task := context.run_state.task) is not None:
        first = tasks.root(context.database, task)
        chats.append(first.session_id)
        said += [task.instruction, first.instruction]
    for chat in dict.fromkeys(filter(None, chats)):
        said += typed_words.in_chat(context.database, chat)
    return not_given(drawn.words, said, listed=draft.listed)


def _faults(drawing: str, drawn: _Drawn) -> JsonObject:
    said: JsonObject = {"drawing": drawing}
    if drawn.errors:
        said["page_errors"] = drawn.errors
    if drawn.cut_off:
        said["words_cut_off"] = drawn.cut_off
    if drawn.unfinished:
        said["unfinished"] = "The page was still drawing when time ran out. Draw less."
    return said


def _draft(args: JsonObject, context: ToolContext) -> tuple[str, _Draft, bool] | str:
    """The drawing the call works on, its id, and whether the call changes it; else why not."""
    html = text(args, "html")
    named = text(args, "drawing")
    ratio: Ratio | None = next((each for each in RATIOS if each == args.get("aspect_ratio")), None)
    if named is None:
        if html is None:
            return tool_error("Give html, the whole page, or the drawing to change.")
        drawing, draft = _started(context.session_id, ratio or "1:1", html)
        return drawing, draft, True
    opened = _opened(named, context)
    if opened is None:
        return tool_error(
            f"No drawing {named!r} is open here. To change a picture that was kept, name it by its "
            "published_id (its file id); otherwise send the whole page as html."
        )
    drawing, draft = opened
    page = html if html is not None else draft.page
    for edit in cast(list[JsonObject], args.get("edits") or []):
        old, new = str(edit.get("old_string", "")), str(edit.get("new_string", ""))
        if (times := page.count(old)) != 1:
            return tool_error(
                f"Nothing changed: an old_string is in the page {times} times, not once: "
                f"{old[:120]!r}"
            )
        page = page.replace(old, new)
    changed = page != draft.page or (ratio is not None and ratio != draft.ratio)
    draft.page, draft.ratio = page, ratio or draft.ratio
    return drawing, draft, changed


def _started(session_id: str, ratio: Ratio, page: str) -> tuple[str, _Draft]:
    drawing = f"drawing-{uuid.uuid4().hex[:10]}"
    draft = _drafts[drawing] = _Draft(session_id, ratio, page)
    while len(_drafts) > _MOST_DRAFTS:
        _drafts.popitem(last=False)
    return drawing, draft


def _opened(named: str, context: ToolContext) -> tuple[str, _Draft] | None:
    """The unfinished drawing of this chat `named` is, or a new one from the page of the kept
    picture it names."""
    draft = _drafts.get(named)
    if draft is not None:
        return (named, draft) if draft.session_id == context.session_id else None
    kept = published_files.drawn_from(context.database, named)
    if kept is None:
        return None
    page = published_files.whole(context.database, kept).decode()
    ratio, _, html = page.partition("\n")
    shape: Ratio | None = next((each for each in RATIOS if f"<!--{each}-->" == ratio), None)
    drawing, draft = _started(context.session_id, shape or "1:1", html if shape else page)
    # What was last drawn here is no draft of this.
    _shown.pop(context.session_id, None)
    picture = published_files.find(context.database, named)
    draft.changes = kept.name
    draft.before = picture and published_files.whole(context.database, picture)
    draft.asked_in = picture and picture.session_id
    draft.listed = _listed(named, context)
    return drawing, draft


def _listed(picture_id: str, context: ToolContext) -> tuple[str, ...]:
    """What the kept picture was found to state that nobody gave."""
    kept = published_files.parts_of(context.database, picture_id)
    if kept is None:
        return ()
    found = json.loads(published_files.whole(context.database, kept))
    return tuple(str(line) for line in found.get("not_given", ()))


@dataclass(frozen=True)
class _NoPicture:
    why: str


async def _with_pictures(page: str, context: ToolContext) -> str | _NoPicture:
    """The page with each `picture:<file id>` it places as the picture itself."""
    for file_id in dict.fromkeys(_PLACED.findall(page)):
        found = reached(file_id, context)
        if found is None:
            return _NoPicture(
                f"No picture {file_id!r} the user sent in this chat or Atlas made: name one by "
                "the id its message or made_files gives."
            )
        try:
            shown = await pictures.prepared(base64.b64encode(found.read()).decode())
        except pictures.Unreadable as error:
            return _NoPicture(f"{found.name} can't be placed: {error}.")
        page = page.replace(f"picture:{file_id}", f"data:{shown.media_type};base64,{shown.data}")
    return page


async def _render(page: str, ratio: Ratio, context: ToolContext) -> _Drawn | str:
    devices = context.services.devices
    if devices is None:
        return tool_error(NO_DESKTOP)
    width, height = _SIZES[ratio]
    try:
        answered = await devices.ask_any_desktop(
            "picture.render",
            {"html": page, "width": width, "height": height},
            within_s=_RENDER_TIMEOUT_S,
            stopped=context.run_state.stopped,
        )
    except NotAnswered as error:
        return tool_error(NO_DESKTOP if error.away else str(error))
    except Refused as error:
        # How an app from before `picture.render` answers it.
        return tool_error(OLD_DESKTOP if error.code == "bad_request" else str(error))
    return _Drawn.model_validate(answered.result)


async def _looked_at(drawn: _Drawn, context: ToolContext) -> str:
    look = context.services.look_at
    if look is None:
        return "Nobody could look at it here. Check your own arithmetic, then finish."
    asked = context.run_state.task.instruction if context.run_state.task else ""
    try:
        return await look(
            Picture(drawn.media_type, drawn.data), f"{_CRITIC}\nThe request: {asked[:2000]}"
        )
    except LookUnavailable as error:
        return f"Nobody could look at it: {error} Check your own arithmetic, then finish."
    except LookFailed as error:
        return f"The look failed: {error}"


def _keep(
    drawing: str,
    draft: _Draft,
    drawn: _Drawn,
    facts: list[str],
    context: ToolContext,
) -> str:
    task = context.run_state.task
    assert task is not None
    now = context.clock().timestamp()
    if not tasks.owned(context.database, task, now=now) or (
        context.run_state.stopped and context.run_state.stopped.is_set()
    ):
        return tool_error("The task stopped before the picture could be kept.")
    name = picture_name(draft.changes or draft.filename, drawn.media_type, context)

    def publish(
        name: str, content: bytes, *, copy_of: str | None = None
    ) -> published_files.PublishedFile:
        return published_files.publish(
            context.database,
            task_id=task.id,
            session_id=context.session_id,
            name=name,
            content=content,
            digest=hashlib.sha256(content).hexdigest(),
            now=now,
            copy_of=copy_of,
            on_a_reply=copy_of is None,
        )

    try:
        file = publish(name, base64.b64decode(drawn.data))
        page = f"<!--{draft.ratio}-->\n{draft.page}".encode()
        publish(f"{Path(name).stem}.html", page, copy_of=file.id)
        if drawn.parts is not None:
            parts = json.dumps({**drawn.parts.model_dump(), "not_given": facts}).encode()
            publish(f"{Path(name).stem}.json", parts, copy_of=file.id)
    except (ValueError, OSError) as error:
        return tool_error(f"The picture was drawn but couldn't be kept: {error}")
    _drafts.pop(drawing, None)
    if shown := _shown.get(context.session_id):
        _shown[context.session_id] = replace(shown, kept=True)
    kept: JsonObject = {
        "file": asdict(file),
        "message": f"Drew {name}; it shows in the chat.",
        "card": "It shows in the chat by itself; put no MEDIA: line for it.",
    }
    if added := [line for line in facts if line not in draft.listed]:
        kept["not_in_their_words"] = added
        kept["say_so"] = "Tell the user in one line that you added these, so they can check them."
    return json.dumps(kept, ensure_ascii=False)


register(
    "DrawPicture",
    schema_from_model(
        "Draw a picture yourself in code and see how it came out: you write one page, it is drawn "
        "to a still picture, and fresh eyes say what they see and what to fix, three looks at "
        "most. Use it when GenerateImage says to, when the user wants a picture drawn in code, or "
        "to change a picture drawn with it. Not for a chart or a "
        "table (a Canvas or a file), and never when the user didn't ask for a picture. Read the "
        "drawing-pictures skill first.\n"
        "Send html for a new drawing, then the drawing it answers with edits, and finish to keep "
        "it. Returns what was seen; with finish, the picture file, shown under your answer.",
        DrawPictureParams,
    ),
    draw,
    makes_file=True,
    namespace="atlas",
    step=("make", "a picture"),
    effects=Effects(acts=True, made_or_sent=True),
)
