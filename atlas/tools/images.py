"""`GenerateImage`: a picture OpenAI's image model makes from a description when the user asks
for one, as Grok Bot's GenerateImage does, published as the task's file, which the chat shows
under the answer, and costed as a model call: held and settled against the task's spending
(`allowances`), and recorded as a traced call of its run (`paid_calls`), which the run's Trace,
`atlas cost` and the spend alarm read
(docs/adr/2026-11-02-atlas-makes-pictures-with-openais-image-model.md)."""

import asyncio
import hashlib
import json
from dataclasses import asdict
from datetime import UTC
from pathlib import Path
from typing import cast

from atlas import config
from atlas.integrations import openai_images
from atlas.integrations.openai_images import (
    MOST_REFERENCE_BYTES,
    MOST_REFERENCES,
    REFERENCE_TYPES,
    SIZES,
    NotMade,
    Reference,
)
from atlas.store import allowances, paid_calls, published_files, tasks
from atlas.store.usage import Usage
from atlas.tools.arguments import text
from atlas.tools.chat_pictures import reached
from atlas.tools.registry import Effects, JsonObject, ToolContext, register, tool_error


async def image_generate(args: JsonObject, context: ToolContext) -> str:
    description = text(args, "description")
    if not description:
        return tool_error("Describe the picture in description.")
    ratio = text(args, "aspect_ratio") or "1:1"
    size = SIZES.get(ratio)
    if size is None:
        return tool_error(f"aspect_ratio is one of {', '.join(SIZES)}, not {ratio!r}.")
    task = context.task
    if task is None:
        return tool_error("Make a picture within a task so its file can be kept.")
    references = await _references(args.get("reference_images"), context)
    if isinstance(references, str):
        return tool_error(references)
    name = _file_name(text(args, "filename"), context)
    held = openai_images.most_cost(description, len(references))
    try:
        reservation = allowances.reserve(held, profile=context.database, kind=allowances.IMAGE)
    except allowances.AllowanceExceeded as error:
        return tool_error(str(error))
    traced = paid_calls.begin(
        context.database,
        kind="image",
        provider="OpenAI",
        model=config.image_model() or "",
        words=description,
        now=context.clock().timestamp(),
    )
    try:
        made = await openai_images.make(description, size, references)
    except NotMade as failed:
        allowances.settle(reservation, failed.cost_usd)
        paid_calls.failed(
            traced,
            status=failed.status,
            message=failed.detail,
            cost_usd=failed.cost_usd or 0.0,
            now=context.clock().timestamp(),
        )
        return tool_error(str(failed))
    except BaseException:
        # Stopped or broken mid-call: whether OpenAI charged is unknown, so it stays uncertain.
        allowances.settle(reservation, None)
        paid_calls.cut(traced, now=context.clock().timestamp())
        raise
    allowances.settle(reservation, made.cost_usd)
    paid_calls.answered(
        traced,
        made=f"a {size} PNG of {len(made.content):,} bytes",
        usage=Usage(
            input_tokens=made.tokens_in,
            output_tokens=made.tokens_out,
            # A delivered picture was charged: with no usage reported, at what it was held at,
            # which its task's spending keeps as uncertain.
            cost_usd=held if made.cost_usd is None else made.cost_usd,
        ),
        now=context.clock().timestamp(),
    )
    if not tasks.owned(context.database, task, now=context.clock().timestamp()) or (
        context.stopped and context.stopped.is_set()
    ):
        return tool_error("The task stopped before the picture could be kept.")
    try:
        file = published_files.publish(
            context.database,
            task_id=task.id,
            session_id=context.session_id,
            name=name,
            content=made.content,
            digest=hashlib.sha256(made.content).hexdigest(),
            now=context.clock().timestamp(),
        )
    except (ValueError, OSError) as error:
        return tool_error(f"The picture was made but couldn't be kept: {error}")
    return json.dumps(
        {
            "file": asdict(file),
            "message": f"Made {name}; it shows in the chat.",
            # The model's alone: the step shows only `message`.
            "card": "It shows in the chat by itself; put no MEDIA: line for it.",
        },
        ensure_ascii=False,
    )


async def _references(ids: object, context: ToolContext) -> list[Reference] | str:
    """The pictures `ids` name, each one the user sent in this chat or one Atlas published; else
    why not, naming the first that isn't."""
    if ids is None:
        return []
    if not isinstance(ids, list):
        return "reference_images is a list of file ids."
    named = [str(each) for each in cast(list[object], ids)]
    if len(named) > MOST_REFERENCES:
        return f"A picture is made from at most {MOST_REFERENCES} reference pictures."
    references: list[Reference] = []
    for file_id in named:
        found = await _reference(file_id, context)
        if isinstance(found, str):
            return found
        references.append(found)
    return references


async def _reference(file_id: str, context: ToolContext) -> Reference | str:
    """The picture `file_id` names: one the user sent in this chat (or with the card this task
    works on), else one Atlas published, read whole."""
    found = reached(file_id, context)
    if found is None:
        return (
            f"No picture {file_id!r} the user sent in this chat or Atlas made: name one by the id "
            "its message or made_files gives."
        )
    if found.media_type not in REFERENCE_TYPES:
        return (
            f"{found.name} isn't a PNG, JPEG or WebP picture, so a picture can't be made from it."
        )
    if found.size > MOST_REFERENCE_BYTES:
        return f"{found.name} is over 50 MB, too big to make a picture from."
    return Reference(found.name, found.media_type, await asyncio.to_thread(found.read))


def _file_name(asked: str | None, context: ToolContext) -> str:
    """The model's name for the file without any folder, as a PNG; else the time it was made."""
    stem = Path(Path(asked or "").name).stem.strip(" .")
    if not stem:
        stem = "picture-" + context.clock().astimezone(UTC).strftime("%Y%m%d-%H%M%S")
    return stem + ".png"


_SCHEMA: JsonObject = {
    "description": (
        "Make a picture from a text description, as a PNG file the user sees in the chat.\n"
        "Only when the user explicitly asks for a picture (an icon, a mockup, an illustration, a "
        "visual asset); never just to be helpful. Not for data visualizations such as charts, "
        "plots or tables: build those from the data with code or a Canvas.\n"
        "Describe it concretely: the subjects, layout, style, colours, any words in it exactly, "
        "and constraints. Set aspect_ratio when the user asks for one. When the user gives "
        "pictures to make it from (a photo they sent, a picture you made), name them in "
        "reference_images.\n"
        "Returns the picture file, shown under your answer. Atlas can't "
        "make videos: say so if asked for one."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "description": {"type": "string", "description": "A detailed description of it."},
            "aspect_ratio": {
                "type": "string",
                "enum": list(SIZES),
                "description": "Its shape, when the user asked for one. 1:1 otherwise.",
            },
            "filename": {
                "type": "string",
                "description": "A name for the file, such as notes-icon.png, without a folder. "
                "Without it, the time it was made names it.",
            },
            "reference_images": {
                "type": "array",
                "items": {"type": "string"},
                "maxItems": MOST_REFERENCES,
                "description": "Pictures to make it from, each by its id: a PNG, JPEG or WebP "
                "the user sent in this chat (the file_id its message names) or one Atlas made "
                "(its published_id).",
            },
        },
        "required": ["description"],
    },
}

register(
    "GenerateImage",
    _SCHEMA,
    image_generate,
    check_fn=openai_images.images_configured,
    makes_file=True,
    namespace="atlas",
    step=("make", "a picture"),
    effects=Effects(acts=True, made_or_sent=True),
)
