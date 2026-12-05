"""The files an `imessage.send` card sends, staged on the Mac in Messages' attachments, the one
place Messages sends a file from. Pattern source: imsg (MIT, openclaw/imsg)."""

import base64
import mimetypes
from collections.abc import Sequence
from pathlib import PurePosixPath
from typing import Literal

from atlas.approvals import card_files
from atlas.connections import file_sources
from atlas.connections.reach import Using
from atlas.devices.devices import Devices, NotAnswered, Refused
from atlas.integrations.errors import ProviderError
from atlas.store.approvals import Card, JsonObject

type Service = Literal["iMessage", "SMS", "RCS"]

MOST_FILES = 10
MOST_BYTES = 100 * file_sources.MB
_CHUNK = 1024 * 1024
_STAGE_WITHIN_S = 30
_CONFIRMING_S = 10
_EACH_FILE_S = 5


class CantSend(Exception): ...


class NotStaged(Exception): ...


def checked(entries: Sequence[JsonObject], service: Service | None, conversation: str) -> None:
    """Raises CantSend for files more than a text from Atlas carries (as far as their sources said
    their sizes), or one that isn't a picture going to an SMS conversation."""
    if (total := file_sources.total_over(entries, MOST_BYTES)) is not None:
        raise CantSend(
            f"The files come to {total}; Atlas sends at most {MOST_BYTES // file_sources.MB} MB"
            " in one text. Send fewer or smaller files, or a link to them."
        )
    if service != "SMS":
        return
    for entry in entries:
        if not _picture(entry):
            raise CantSend(
                f"{entry['name']} can't go to {conversation}: it's an SMS conversation, and SMS"
                " takes only pictures. iMessage takes any file, but SMS doesn't: share it by email"
                " or a link instead."
            )


def sending_within_s(files: int) -> float:
    return _CONFIRMING_S + _EACH_FILE_S * files if files else 0


async def staged(card: Card, using: Using, devices: Devices) -> list[str]:
    """The paths imessage.send takes, in the card's order. Raises NotStaged, saying which file
    and that nothing was sent."""
    entries = card_files.carried(card.kind, card.payload)
    try:
        files = await file_sources.fetch_all(
            entries,
            using,
            most_bytes=MOST_BYTES,
            too_big=f"The files come to over {MOST_BYTES // file_sources.MB} MB, the most Atlas"
            " sends in one text. Nothing was sent.",
            nothing="Nothing was sent.",
        )
    except ProviderError as error:
        raise NotStaged(str(error)) from error
    paths: list[str] = []
    for name, file in zip(_names(entries), files, strict=True):
        path = await _stage(card, name, file.content, using, devices)
        if path in paths:
            raise NotStaged(f"Two files would go as {name}. Nothing was sent.")
        paths.append(path)
    return paths


async def _stage(card: Card, name: str, content: bytes, using: Using, devices: Devices) -> str:
    offset = 0
    while True:
        chunk = content[offset : offset + _CHUNK]
        end = offset + len(chunk) >= len(content)
        params = {
            "card": card.id,
            "name": name,
            "offset": offset,
            "data": base64.b64encode(chunk).decode(),
            "end": end,
        }
        try:
            answered = await devices.ask(
                "imessage",
                "imessage.stage",
                params,
                within_s=_STAGE_WITHIN_S,
                device_id=card.connection_id,
                stopped=using.stopped,
            )
        except Refused as refused:
            raise NotStaged(f"{name}: {refused.message} Nothing was sent.") from refused
        except NotAnswered as error:
            raise NotStaged(f"{name}: {error} Nothing was sent.") from error
        offset += len(chunk)
        if end:
            return str(answered.result["path"])


def _names(entries: Sequence[JsonObject]) -> list[str]:
    names: list[str] = []
    for entry in entries:
        name = str(entry["name"])
        path = PurePosixPath(name)
        stem, suffix = (name[: -len(path.suffix)], path.suffix) if path.suffix else (name, "")
        number = 1
        while name in names:
            number += 1
            name = f"{stem} {number}{suffix}"
        names.append(name)
    return names


def _picture(entry: JsonObject) -> bool:
    media_type = str(entry.get("media_type") or mimetypes.guess_type(str(entry["name"]))[0] or "")
    return media_type.startswith("image/")
