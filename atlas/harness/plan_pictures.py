"""A picture made on the user's own ChatGPT plan: their Codex, started afresh with its picture tool
the only one of its own switched on, makes one picture and ends
(docs/adr/2026-12-22-a-chatgpt-plan-makes-its-own-pictures.md)."""

import asyncio
import base64
import binascii
import json
import logging
import re
import shutil
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from atlas.harness import codex_program, codex_subscription, codex_wire, subscription_choice
from atlas.harness.codex_app_server import CodexBroke
from atlas.image_models import PlanHasNoPictures, PlanPictureFailed, Ratio
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.model_keys import SignInFolder
from atlas.store.sessions import JsonObject

logger = logging.getLogger(__name__)

# Codex says its picture tool takes a few minutes.
_WAIT_SECONDS = 300.0
_INSTRUCTIONS = (
    "You make one picture with the image_gen.imagegen tool. The message is a JSON object. Call the"
    " tool once, at once: its prompt is `description` word for word, then `shape` as the picture's"
    " aspect ratio. When `reference_pictures` is there, pass every path in it, in order, as"
    " referenced_image_paths, and never any other path. Never ask a question and never call the"
    " tool twice. If the tool fails, say why in one short sentence, from the tool's own words."
)
_SHAPES: dict[Ratio, str] = {
    "1:1": "1:1, square",
    "4:3": "4:3, landscape",
    "3:4": "3:4, portrait",
    "16:9": "16:9, wide landscape",
    "9:16": "9:16, tall portrait",
}
AT_THE_PICTURE_LIMIT = (
    "Your ChatGPT plan has reached its limit for pictures for now. Try again once it resets, ask"
    " Atlas to draw it instead, or pick an image model in Settings › Models › Image."
)
NOT_FINISHED = "Codex stopped before it finished the picture. Try again."
OWN_TOOL = "Codex started a tool Atlas doesn't allow, so Atlas stopped the picture."
OTHER_PICTURES = "Codex didn't make it from the pictures it was given, so Atlas didn't keep it."


class PlanPictures:
    """The user's ChatGPT plan as a maker of pictures, for a profile whose chats run on it."""

    def __init__(self, database: sqlite3.Connection) -> None:
        self._database = database

    def available(self) -> bool:
        return codex_subscription.may_make_pictures(self._database)

    async def make(self, description: str, ratio: Ratio, references: Sequence[bytes]) -> bytes:
        sign_in = codex_subscription.signed_in_with(self._database)
        codex = codex_subscription.users_codex()
        if codex is None:
            raise PlanPictureFailed(codex_subscription.not_installed(sign_in))
        if subscription_choice.atlas_folder_gone("chatgpt", sign_in):
            raise PlanPictureFailed(codex_subscription.SIGN_IN_WORDS["atlas-signed-out"])
        plan = waterfall_store.subscription_for(self._database, "chatgpt")
        thread = ""
        try:
            with codex_subscription.work_folder() as folder:
                async with (
                    asyncio.timeout(_WAIT_SECONDS),
                    codex_program.opened_for_pictures(
                        codex, Path(folder), sign_in, chosen_model=plan.model if plan else None
                    ) as opened,
                ):
                    if refused := codex_wire.refused_words(opened.account, sign_in):
                        raise PlanPictureFailed(refused)
                    codex_subscription.found_on(sign_in, opened.plan)
                    if opened.plan in codex_subscription.PLANS_WITHOUT_PICTURES:
                        raise PlanHasNoPictures("ChatGPT Free doesn't make pictures in Codex.")
                    thread, _ = await codex_program.start_thread(opened, [], _INSTRUCTIONS)
                    asked = await _request(opened.work, description, ratio, references)
                    return await _picture(opened, thread, sign_in, asked)
        except TimeoutError as slow:
            raise PlanPictureFailed("ChatGPT took too long to make the picture.") from slow
        except (CodexBroke, OSError) as broke:
            logger.warning("a picture on the ChatGPT plan broke: %s", broke)
            raise PlanPictureFailed(NOT_FINISHED) from broke
        finally:
            # Once Codex has ended, so none is saved after.
            await asyncio.to_thread(_forget_copy, thread, sign_in)


@dataclass(frozen=True)
class _Request:
    """What Codex is asked for, as JSON, and the reference pictures it may read."""

    words: str
    given: tuple[Path, ...]


async def _request(
    folder: Path, description: str, ratio: Ratio, references: Sequence[bytes]
) -> _Request:
    given = tuple(folder / f"reference-{number}" for number, _ in enumerate(references, 1))
    for path, content in zip(given, references, strict=True):
        await asyncio.to_thread(path.write_bytes, content)
    asked: JsonObject = {"description": description, "shape": _SHAPES[ratio]}
    if given:
        asked["reference_pictures"] = [str(path) for path in given]
    return _Request(json.dumps(asked, ensure_ascii=False), given)


async def _picture(
    opened: codex_program.Opened, thread: str, sign_in: SignInFolder, asked: _Request
) -> bytes:
    said: JsonObject = {"type": "text", "text": asked.words, "text_elements": []}
    started = await opened.connection.request("turn/start", {"threadId": thread, "input": [said]})
    turn = str(cast(JsonObject, started.get("turn") or {}).get("id") or "")
    item = await _made(opened, thread, turn, sign_in)
    read = [str(each["path"]) for each in cast(list[JsonObject], item.get("inputImages") or [])]
    if _real(read) != _real(asked.given):
        logger.warning("Codex read %s of the %s pictures given", len(read), len(asked.given))
        raise PlanPictureFailed(OTHER_PICTURES)
    try:
        return base64.b64decode(str(item["result"]), validate=True)
    except binascii.Error as unreadable:
        raise PlanPictureFailed(NOT_FINISHED) from unreadable


def _real(paths: Sequence[str | Path]) -> set[Path]:
    return {Path(path).resolve() for path in paths}


async def _made(
    opened: codex_program.Opened, thread: str, turn: str, sign_in: SignInFolder
) -> JsonObject:
    """The finished picture's item, as soon as Codex has it: nothing after it is waited for, so the
    plan pays for no more words. Raises PlanPictureFailed, saying why, when there is none."""
    said, kind = "", None
    while (message := await opened.connection.next()) is not None:
        if "id" in message:
            await codex_program.decline(opened, message)
            continue
        if not codex_wire.matches_turn(message, thread, turn):
            continue
        match message:
            case {"method": "item/started", "params": {"item": {**item}}}:
                _refuse_other_tools(cast(JsonObject, item))
            case {
                "method": "item/completed",
                "params": {"item": {"type": "imageGeneration", **item}},
            }:
                if _finished(cast(JsonObject, item)):
                    return cast(JsonObject, item)
            case {"method": "item/completed", "params": {"item": {"type": "agentMessage", **item}}}:
                said += str(item.get("text") or "")
            case {"method": "error", "params": {"error": {**error}, "willRetry": False}}:
                kind = codex_wire.error_kind(cast(JsonObject, error))
            case {"method": "turn/completed"}:
                raise _why(said, kind, sign_in)
            case _:
                pass
    raise PlanPictureFailed(NOT_FINISHED)


def _refuse_other_tools(item: JsonObject) -> None:
    if item.get("type") not in codex_program.CODEX_PICTURE_MAY:
        logger.warning("Codex, making a picture, started %s", codex_program.own_tool_label(item))
        raise PlanPictureFailed(OWN_TOOL)


def _finished(item: JsonObject) -> bool:
    """Whether the picture `item` is there. One that failed is not, and Codex goes on to say why,
    but for the plan's own picture limit, which it names here alone."""
    failure = item.get("failure")
    if isinstance(failure, dict) and cast(JsonObject, failure).get("type") == "usageLimitExceeded":
        raise PlanPictureFailed(AT_THE_PICTURE_LIMIT)
    return item.get("status") == "completed" and bool(item.get("result"))


def _why(said: str, kind: str | None, sign_in: SignInFolder) -> PlanPictureFailed:
    """Why a turn ended with no picture: what went wrong with the plan, else ChatGPT's words."""
    if kind is not None:
        return PlanPictureFailed(codex_wire.failure(kind, sign_in)[0])
    if words := " ".join(said.split()):
        return PlanPictureFailed(f"ChatGPT didn't make the picture: {words}")
    return PlanPictureFailed(NOT_FINISHED)


def _forget_copy(thread: str, sign_in: SignInFolder) -> None:
    """Delete the copy Codex saves of this thread's picture in its own folder. Only a plain thread
    id names a folder there: an empty one would name every picture the user's Codex ever made."""
    if re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z_-]*", thread):
        copies = codex_program.codex_home(sign_in) / "generated_images"
        shutil.rmtree(copies / thread, ignore_errors=True)
