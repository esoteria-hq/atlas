"""`SaveCanvasImage`: a picture copied into a Canvas's own store, as Grok Bot's WriteCanvasAsset
does (.scratch/live-pages/issues/03): from a file in the file shape (the cloud computer, a file in
the chat) or inline base64, a PNG, JPEG, WebP or GIF by its bytes, at most 5 MB (1 MB inline),
20 to a Canvas and 8 MB in all: a shared page carries every picture inline, for anyone with its
link. The kit's `Image src="asset:<name>"` shows it; the picture travels inside the
Canvas's page, which still loads nothing from anywhere."""

import base64
import binascii
import json
import re

from atlas.connections import file_sources
from atlas.store import canvas_images, canvases
from atlas.tools.arguments import text
from atlas.tools.file_shape import file_bytes, named
from atlas.tools.registry import Effects, JsonObject, ToolContext, register, tool_error

MOST_BYTES = 5 * 1024 * 1024
MOST_INLINE_BYTES = 1024 * 1024
MOST_PICTURES = 20
# All of a Canvas's pictures together: its shared page and website copy carry them inline.
MOST_TOTAL_BYTES = 8 * 1024 * 1024
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def media_type(picture: bytes) -> str | None:
    """A picture's kind by its first bytes; None for anything but PNG, JPEG, GIF or WebP."""
    if picture.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if picture.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if picture[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if picture[:4] == b"RIFF" and picture[8:12] == b"WEBP":
        return "image/webp"
    return None


async def _picture(args: JsonObject, context: ToolContext) -> tuple[bytes, str] | str:
    """The picture's bytes and the name its file gives; or why not."""
    given = args.get("data")
    if isinstance(given, str) and given:
        try:
            picture = base64.b64decode(given, validate=True)
        except (binascii.Error, ValueError):
            return "data isn't base64; give the picture's bytes as base64, or the file instead."
        if len(picture) > MOST_INLINE_BYTES:
            return "A picture given inline is at most 1 MB; give it as a file instead."
        return picture, ""
    shape = named(args.get("file"))
    if shape is None:
        return "Give the picture as file (a cloud computer path or a file in the chat) or data."
    try:
        found = await file_bytes(shape, context, most_bytes=MOST_BYTES)
    except file_sources.Refused as refused:
        return str(refused)
    return found.content, found.name


async def keep(args: JsonObject, context: ToolContext) -> str:
    found = canvases.find(context.database, text(args, "canvas_id") or "")
    if found is None:
        return tool_error("No Canvas has this canvas_id. Write it first with canvas_write.")
    got = await _picture(args, context)
    if isinstance(got, str):
        return tool_error(got)
    picture, file_name = got
    if len(picture) > MOST_BYTES:
        return tool_error("A picture is at most 5 MB.")
    kind = media_type(picture)
    if kind is None:
        return tool_error("Only a PNG, JPEG, WebP or GIF picture goes in a Canvas.")
    name = text(args, "name") or re.sub(r"[^A-Za-z0-9._-]+", "-", file_name.rsplit(".", 1)[0])
    if not _NAME.fullmatch(name or ""):
        return tool_error("Name it with letters, digits, dots, dashes or _, up to 64 characters.")
    held = canvas_images.listed(context.database, found.id)
    if len(held) >= MOST_PICTURES and all(each.name != name for each in held):
        return tool_error("A Canvas holds at most 20 pictures; replace one by its name.")
    others = sum(each.size for each in held if each.name != name)
    if others + len(picture) > MOST_TOTAL_BYTES:
        return tool_error(
            "A Canvas holds at most 8 MB of pictures in all; make this one smaller, or replace "
            "or drop another by its name."
        )
    canvas_images.put(context.database, found.id, name, kind, picture, context.clock().timestamp())
    context.database.commit()
    return json.dumps(
        {
            "canvas_id": found.id,
            "name": name,
            "src": f"asset:{name}",
            "message": f"Kept the picture in {found.title}.",
            "use": f'Show it with <Image src="asset:{name}" alt="…" />, before or after this.',
        },
        ensure_ascii=False,
    )


register(
    "SaveCanvasImage",
    {
        "description": (
            "Add a picture (a screenshot, a rendered chart, a picture from the web) to a Canvas so "
            "it can show it. The picture comes from file (a file on the cloud computer or in the "
            "chat) or data (inline base64); either way its bytes are copied into the Canvas's own "
            "store, so the page never reaches the cloud computer or the web. A picture from the "
            "web is downloaded to the cloud computer first. Returns the asset:<name> reference "
            'for the kit\'s <Image src="asset:<name>" alt="…" />; the Canvas must exist, and the '
            "write that references the picture may come before or after it. PNG, JPEG, WebP or "
            "GIF by its bytes, at most 5 MB (1 MB inline), 20 and 8 MB in all to a Canvas; the "
            "same name replaces the picture. Not for attaching a file to a chat."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "canvas_id": {"type": "string", "description": "The Canvas, from ListCanvases."},
                "file": {**file_sources.SHAPE, "description": "The source picture file."},
                "data": {"type": "string", "description": "The picture's bytes as base64."},
                "name": {
                    "type": "string",
                    "description": "The name its reference takes; defaults to its file's name.",
                },
            },
            "required": ["canvas_id"],
        },
    },
    keep,
    namespace="atlas",
    step=("save", "a picture in a Canvas"),
    effects=Effects(acts=True, made_or_sent=True),
)
