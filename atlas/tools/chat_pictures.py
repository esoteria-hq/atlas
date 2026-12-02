"""A picture a tool names by its id: one the user sent in this chat (or with the answer to the card
the task works on; a Subagent's chat is its root's), else one Atlas made. GenerateImage's
reference pictures and a deck's slide pictures are named this way, and a deck keeps its slides'
pictures as its own hidden versions, which any chat's rebuild reads."""

import asyncio
import hashlib
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, cast

from atlas import config
from atlas.document_models import DocumentSpec
from atlas.pictures import Unreadable, for_a_slide
from atlas.store import message_files, published_files, task_inputs
from atlas.store.published_files import PublishedFile
from atlas.tools.registry import ToolContext

logger = logging.getLogger(__name__)

# A kept picture's extension by its first bytes: a slide's pictures are only these
# (`pictures.for_a_slide`).
_EXTENSIONS = {b"\x89PNG": ".png", b"\xff\xd8\xff": ".jpg", b"GIF8": ".gif"}


@dataclass(frozen=True)
class Reached:
    """A file found by its id: its name, media type and size as kept, and how to read it whole."""

    name: str
    media_type: str
    size: int
    read: Callable[[], bytes]


def reached(file_id: str, context: ToolContext) -> Reached | None:
    """The file `file_id` names: one the user sent in this chat, or with the card this task works
    on, else one Atlas made; None for any other id, another chat's file among them."""
    sent = message_files.in_session(context.database, context.session_id, file_id)
    if sent is None and context.task is not None:
        sent = task_inputs.readable_for_task(context.database, context.task, file_id)
    if sent is not None:
        return Reached(sent.name, sent.media_type, sent.size, partial(message_files.content, sent))
    made = published_files.find(context.database, file_id)
    if made is not None:
        read = partial(published_files.whole, context.database, made)
        return Reached(made.name, made.media_type, made.size, read)
    return None


async def slide_pictures(spec: DocumentSpec, context: ToolContext) -> dict[int, bytes]:
    """The bytes of each slide's `picture` by the slide's place in `spec.slides`, as the slide
    holds it (a WebP or HEIC redrawn as a JPEG, or a PNG when it has transparency). Raises
    ValueError naming the slide, for an id this chat can't reach, a file over the document input
    limit, or one that isn't a picture a slide can hold."""
    pictures: dict[int, bytes] = {}
    most_mb = config.file_reading_settings().input_mb
    for place, slide in enumerate(spec.slides):
        if not slide.picture:
            continue
        said = f"Slide {place + 1}'s picture"
        found = reached(slide.picture, context)
        if found is None:
            raise ValueError(
                f"{said}: no picture {slide.picture!r} was sent in this chat or made by Atlas."
                " Name one by the file_id its message names or the published_id its result gave."
            )
        # Judged on the file as sent, before it is read or redrawn, so an oversized one is never
        # decoded; a redrawn one is at most `pictures.LONG_SIDE` on its long side.
        if found.size > most_mb * 1024 * 1024:
            raise ValueError(f"{said}: {found.name} is over {most_mb:.0f} MB, too big for a deck.")
        content = await asyncio.to_thread(found.read)
        try:
            pictures[place] = await asyncio.to_thread(for_a_slide, content)
        except Unreadable as error:
            raise ValueError(
                f"{said}: {found.name} isn't a PNG, JPEG, GIF, WebP or HEIC picture, so it can't"
                " go on a slide. Name one that is."
            ) from error
    return pictures


def kept_with(
    deck: PublishedFile, kept: dict[str, Any], pictures: Mapping[int, bytes], context: ToolContext
) -> dict[str, Any]:
    """`deck`'s kept source `kept`, each slide's picture named by a hidden version of `deck`
    holding it as placed (`copy_of`): a picture the user sent reaches only its own chat, so a
    rebuild elsewhere, or after the chat is gone, was refused it. A picture that can't be kept
    (the store full) stays named by its id, which still reaches it where it was sent."""
    slides = [dict(each) for each in cast(list[dict[str, Any]], kept.get("slides") or [])]
    task = context.task
    assert task is not None
    for place, content in pictures.items():
        extension = next(e for start, e in _EXTENSIONS.items() if content.startswith(start))
        name = f"{Path(deck.name).stem} slide {place + 1} picture{extension}"
        try:
            copy = published_files.publish(
                context.database,
                task_id=task.id,
                session_id=task.session_id,
                name=name,
                content=content,
                digest=hashlib.sha256(content).hexdigest(),
                now=context.clock().timestamp(),
                copy_of=deck.id,
            )
        except (ValueError, OSError) as error:
            logger.warning("%s's picture wasn't kept with the deck: %s", name, error)
            continue
        slides[place]["picture"] = copy.id
    return {**kept, "slides": slides} if pictures else kept
