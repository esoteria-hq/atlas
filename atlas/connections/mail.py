"""Email in any connection, whatever its provider: search, read, answer, send and save drafts, and
an attachment's bytes. Tools and approvals call these; each goes to the connection's mail client
(Gmail or Outlook)."""

from datetime import timedelta

from atlas.connections.clients import Mail, needed
from atlas.connections.reach import Reach
from atlas.integrations.mail_types import (
    Attachment,
    DraftInMail,
    MailThread,
    Outgoing,
    ReplyTo,
    SearchFields,
    ThreadSummary,
)


async def search(reach: Reach, fields: SearchFields, *, limit: int) -> list[ThreadSummary]:
    """The threads (Outlook: conversations) the fields find, newest first. Raises
    ProviderError."""
    return await _mail(reach).search(reach, fields, limit=limit)


async def read_thread(reach: Reach, thread_id: str) -> MailThread:
    return await _mail(reach).read_thread(reach, thread_id)


async def reply_to(reach: Reach, thread_id: str) -> ReplyTo:
    return await _mail(reach).reply_to(reach, thread_id)


async def send(reach: Reach, email: Outgoing) -> str:
    """Send it; the sent message's id. The caller has the rep's approval. Raises ProviderError."""
    return await _mail(reach).send(reach, email)


async def find_sent(reach: Reach, stamp: str, *, since: float, until: float) -> str | None:
    """The id `send` gave the email carrying `stamp` (its card's id), sent from `since` to `until`
    (Unix seconds); None when it isn't in the account's sent mail. Raises ProviderError when the
    provider can't say."""
    return await _mail(reach).find_sent(reach, stamp, since=since, until=until)


def sent_lags_by(reach: Reach) -> timedelta:
    """How long after the provider took a send `find_sent` may still not find it."""
    return _mail(reach).sent_lags_by


async def link(reach: Reach, message_id: str) -> str | None:
    """Where a message `send` sent opens in its mail app; None when the provider gives no way to.
    Raises ProviderError."""
    return await _mail(reach).link(reach, message_id)


async def save_draft(
    reach: Reach, email: Outgoing, *, replacing: DraftInMail | None = None
) -> DraftInMail:
    """Save it to the account's drafts; the draft as saved. `replacing` is a draft Atlas saved
    before, which this one takes the place of (one draft, never a second) while it is still as
    Atlas left it; once the user sent or deleted that one, it is saved as a new draft. Raises
    DraftChanged, saving nothing, when the user changed that draft since; ProviderError."""
    return await _mail(reach).save_draft(reach, email, replacing=replacing)


async def attachment_info(reach: Reach, message_id: str, attachment_id: str) -> Attachment:
    return await _mail(reach).attachment_info(reach, message_id, attachment_id)


async def attachment(reach: Reach, message_id: str, attachment_id: str) -> bytes:
    return await _mail(reach).attachment(reach, message_id, attachment_id)


async def signature(reach: Reach) -> str:
    """The rep's signature for the account (HTML); "" for none. Raises ProviderError."""
    return await _mail(reach).signature(reach)


def _mail(reach: Reach) -> Mail:
    return needed(reach.clients.mail, reach)
