"""Read a campaign's owned mailbox threads for replies, so no follow-up trusts an old check."""

import sqlite3
from email.utils import getaddresses, parseaddr

import httpx

from atlas.connections import mail, mail_reading
from atlas.connections.reach import Reach, Using, reach_by_id
from atlas.integrations.errors import ProviderError
from atlas.integrations.mail_types import MailThread
from atlas.store import campaign_events
from atlas.store.rolodex_people import rep_addresses
from atlas.store.rolodex_rules import is_address
from atlas.text_security import redact


class Unchecked(Exception):
    """The person's earlier campaign threads couldn't be read, so a reply can't be ruled out."""


async def replied(database: sqlite3.Connection, using: Using, campaign_id: str, email: str) -> bool:
    """Read every thread this campaign's mailbox sends opened with `email` and record any reply
    in them; whether that person has now replied, bounced or opted out. A first touch has no
    thread to read. Raises Unchecked when a thread can't be read."""
    for operation_id, connection_id, thread_id in campaign_events.owned_threads(
        database, campaign_id, email
    ):
        if campaign_events.stopped(database, campaign_id, email):
            break
        reach = reach_by_id(using, connection_id)
        if reach is None or not mail_reading.readable(reach):
            raise Unchecked("The campaign's mailbox can't be read to check for a reply.")
        try:
            thread = await mail.read_thread(reach, thread_id)
            if thread.thread_id != thread_id:
                raise Unchecked("The mailbox returned a different email thread.")
            await record_replies(
                database, campaign_id, operation_id, thread, reach, now=using.clock().timestamp()
            )
        except (ProviderError, httpx.HTTPError) as error:
            raise Unchecked(f"The earlier email thread couldn't be read: {error}") from error
    return campaign_events.stopped(database, campaign_id, email)


async def record_replies(
    database: sqlite3.Connection,
    campaign_id: str,
    operation_id: str,
    thread: MailThread,
    reach: Reach,
    *,
    now: float,
) -> bool:
    """Record each message someone other than the rep sent to the campaign's mailbox in this
    owned thread as a reply; whether any was new."""
    changed = False
    rep = rep_addresses(database) | {reach.account.casefold()}
    for message in thread.messages:
        sender = parseaddr(message.sender)[1].casefold()
        recipients = {address.casefold() for _, address in getaddresses([message.to, message.cc])}
        if not is_address(sender) or sender in rep or reach.account.casefold() not in recipients:
            continue
        changed |= campaign_events.record(
            database,
            campaign_id=campaign_id,
            operation_id=operation_id,
            connection_id=reach.connection.id,
            external_id=message.message_id,
            kind="reply",
            thread_id=thread.thread_id,
            occurred_at=message.date,
            evidence={
                "provider": reach.connection.provider,
                "kind": "authenticated provider thread read",
                "from": message.sender,
                "to": message.to,
                "subject": message.subject,
                "text": redact(message.text)[:20000],
            },
            now=now,
        )
    return changed
