"""What a card shows beyond its fields, read when the user opens it: a reply card's thread and the
email it answers, whole, through its mail account; and a card's files (an email's attachments, a
Slack message's or a text's files), fetched as they would be to send and kept briefly so reading
one a chunk at a time fetches it once."""

import base64
from typing import Any, cast

import httpx

from atlas.api.contracts.approval_email import (
    ApprovalOriginalResult,
    ApprovalThreadResult,
    CardFileReadResult,
    ThreadMessage,
)
from atlas.approvals import approvals, card_files, email_original
from atlas.connections import file_sources
from atlas.connections.files import FileContent
from atlas.connections.reach import Reach, Using, reach_by_id
from atlas.integrations.errors import ProviderError
from atlas.store.approvals import Card, find_card

# The most of a card file one read gives back.
_CHUNK = 1024 * 1024


class CardReads:
    """Reads of what a card holds, each raising approvals.CardRefused when it can't be read."""

    def __init__(self, using: Using) -> None:
        self._using = using
        # Card files read to show them, kept briefly (`attached`).
        self._card_files: dict[tuple[str, int], tuple[float, FileContent]] = {}

    async def thread(self, card_id: str) -> ApprovalThreadResult:
        """Each message of a reply card's thread, oldest first. Raises approvals.CardRefused."""
        card, reach = self._reply(card_id)
        try:
            listed = await email_original.thread(reach, str(card.payload["thread_id"]))
        except (ProviderError, httpx.HTTPError) as error:
            raise approvals.CardRefused("Atlas couldn't read that thread just now.") from error
        return ApprovalThreadResult(
            messages=[
                ThreadMessage(
                    message_id=m.message_id,
                    sender=m.sender,
                    date=m.date,
                    preview=m.preview,
                    mine=m.mine,
                    draft=m.draft,
                )
                for m in listed
            ]
        )

    async def original(
        self, card_id: str, message_id: str | None, *, pictures: bool, quoted: bool
    ) -> ApprovalOriginalResult:
        """A message of a reply card's thread (the one it answers unless named), whole. Raises
        approvals.CardRefused."""
        card, reach = self._reply(card_id)
        answered = cast(dict[str, Any], card.payload.get("replying_to") or {})
        try:
            found = await email_original.original(
                reach,
                str(card.payload["thread_id"]),
                message_id or answered.get("message_id"),
                pictures=pictures,
                quoted=quoted,
            )
        except (ProviderError, httpx.HTTPError) as error:
            raise approvals.CardRefused("Atlas couldn't read that email just now.") from error
        message = found.message
        return ApprovalOriginalResult(
            sender=message.sender,
            to=message.to,
            cc=message.cc,
            date=message.date,
            subject=message.subject,
            page=found.page,
            pictures_left_out=found.pictures_left_out,
            has_quoted=found.has_quoted,
            lines=found.lines,
        )

    async def card_file(
        self, card_id: str, index: int, offset: int, name: str | None = None
    ) -> CardFileReadResult:
        """A chunk of a card's file (an email's attachment, a Slack message's or a text's file),
        at `index` on the card, named `name` when given. Raises approvals.CardRefused."""
        content = await self.attached(card_id, index, name)
        chunk = content.content[offset : offset + _CHUNK]
        following = offset + len(chunk)
        return CardFileReadResult(
            data=base64.b64encode(chunk).decode(),
            next_offset=following,
            eof=following >= len(content.content),
            size=len(content.content),
            media_type=content.mime_type,
        )

    def _reply(self, card_id: str) -> tuple[Card, Reach]:
        """A reply card and the mail account it goes from. Raises approvals.CardRefused."""
        card = find_card(self._using.database, card_id)
        if card is None or card.kind != "email.send" or not card.payload.get("thread_id"):
            raise approvals.CardRefused("That card isn't a reply to an email.")
        reach = reach_by_id(self._using, card.connection_id) if card.connection_id else None
        if reach is None:
            raise approvals.CardRefused("Its mail account isn't connected any more.")
        return card, reach

    async def attached(self, card_id: str, index: int, name: str | None = None) -> FileContent:
        """A file a card sends, fetched through file sources as it would be to send (checked
        against the digest the card pinned); the last few kept a minute, so reading one a chunk at
        a time, or its words after its bytes, fetches it once. Given `name`, a place that now
        holds another file (the user took one before it off) is refused. Raises
        approvals.CardRefused."""
        kept = self._card_files.get((card_id, index))
        now = self._using.clock().timestamp()
        if kept and now - kept[0] < 60 and name in (None, kept[1].name):
            return kept[1]
        card = find_card(self._using.database, card_id)
        listed = card_files.carried(card.kind, card.payload) if card else []
        if card is None or not 0 <= index < len(listed):
            raise approvals.CardRefused("That file isn't on this card.")
        if name is not None and str(listed[index]["name"]) != name:
            raise approvals.CardRefused(
                "The card's files changed since this one opened: open it from the card again."
            )
        # A file kept by Atlas needs no account; one in an account is read through its own, or
        # (pinned before file sources) through the card's.
        reach = reach_by_id(self._using, card.connection_id) if card.connection_id else None
        try:
            content = await file_sources.fetch(listed[index], self._using, reach)
        except ProviderError as error:
            raise approvals.CardRefused(str(error)) from error
        except httpx.HTTPError as error:
            raise approvals.CardRefused("Atlas couldn't fetch that file just now.") from error
        self._card_files = {
            key: value for key, value in self._card_files.items() if now - value[0] < 60
        } | {(card_id, index): (now, content)}
        return content
