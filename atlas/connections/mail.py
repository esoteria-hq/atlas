"""Email in any connection, whatever its provider: search, read, answer, send and save drafts, and
an attachment's bytes."""

from datetime import timedelta

from atlas.connections.clients import Mail, needed
from atlas.connections.reach import Reach
from atlas.integrations.mail_types import (
    Attachment,
    DraftInMail,
    MailMessage,
    MailThread,
    Outgoing,
    ReplyTo,
    SearchFields,
    SendAs,
    ThreadSummary,
)


async def search(reach: Reach, fields: SearchFields, *, limit: int) -> list[ThreadSummary]:
    """Threads (Outlook: conversations), newest first. Raises ProviderError."""
    return await _mail(reach).search(reach, fields, limit=limit)


async def read_thread(reach: Reach, thread_id: str) -> MailThread:
    return await _mail(reach).read_thread(reach, thread_id)


async def read_message(reach: Reach, message_id: str) -> MailMessage:
    return await _mail(reach).read_message(reach, message_id)


async def reply_to(reach: Reach, thread_id: str) -> ReplyTo:
    return await _mail(reach).reply_to(reach, thread_id)


async def send(reach: Reach, email: Outgoing) -> str:
    """The caller has the user's approval. Raises ProviderError."""
    return await _mail(reach).send(reach, email)


async def find_sent(reach: Reach, stamp: str, *, since: float, until: float) -> str | None:
    """None when it isn't in the account's sent mail from `since` to `until` (Unix seconds).
    Raises ProviderError when the provider can't say."""
    return await _mail(reach).find_sent(reach, stamp, since=since, until=until)


def sent_lags_by(reach: Reach) -> timedelta:
    return _mail(reach).sent_lags_by


async def link(reach: Reach, message_id: str) -> str | None:
    """None when the provider gives no way to. Raises ProviderError."""
    return await _mail(reach).link(reach, message_id)


async def save_draft(
    reach: Reach, email: Outgoing, *, replacing: DraftInMail | None = None
) -> DraftInMail:
    """`replacing`, a draft Atlas saved before, is replaced while it is still as Atlas left it;
    once the user sent or deleted it, this is saved as a new draft. Raises DraftChanged, saving
    nothing, when the user changed that draft since; ProviderError."""
    return await _mail(reach).save_draft(reach, email, replacing=replacing)


async def attachment_info(reach: Reach, message_id: str, attachment_id: str) -> Attachment:
    return await _mail(reach).attachment_info(reach, message_id, attachment_id)


async def attachment(reach: Reach, message_id: str, attachment_id: str) -> bytes:
    return await _mail(reach).attachment(reach, message_id, attachment_id)


async def signature(reach: Reach) -> str:
    """HTML; "" for none. Raises ProviderError."""
    return await _mail(reach).signature(reach)


async def send_as_options(reach: Reach) -> list[SendAs]:
    """Verified addresses the account can send from, primary first. Raises ProviderError."""
    return await _mail(reach).send_as_options(reach)


def _mail(reach: Reach) -> Mail:
    return needed(reach.clients.mail, reach)
