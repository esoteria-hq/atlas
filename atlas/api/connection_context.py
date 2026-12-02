"""Bounded connection previews and fresh assessment share current grant-fenced reads."""

from atlas import config, mail_evidence
from atlas.api import source_authority
from atlas.connections import mail, mail_reading
from atlas.connections.reach import Reach
from atlas.store import observations


async def read(reach: Reach) -> dict[str, object] | None:
    account, now = reach.connection, reach.using.clock().timestamp()
    if not source_authority.permits(reach):
        return None
    context: dict[str, object] = {
        "account_grants": observations.grants_of(account),
        "connection": {
            "id": account.id,
            "provider": account.provider,
            "address": account.address,
            "state": account.state,
        },
        "complete_history": False,
        "purpose": (
            "The user just connected this account; nothing in it changed. This is your first "
            "assessment of it. Mainly look at this account: learn what is going on in its recent "
            "activity and whether anything there needs the user now, such as someone waiting on "
            "their reply, a promise or deadline coming due, or a meeting to prepare for. Look "
            "into the user's other apps only to understand something you found here, not to "
            "search through them. What is recent and still going on matters; old or finished "
            "work doesn't. For each real unfinished thing, add it to Open items once, with when "
            "to check again, rather than adding and editing many. This preview is limited; read "
            "more of this account through your tools as needed, and finish once you know what "
            "needs the user: you don't need to read everything. "
            "Prepare what you can. Show a card only for useful work the sources support, "
            "something the user needs to decide or do, or an access failure that stops this "
            "assessment; otherwise finish quietly, since they already know the account is "
            "connected. Keep ordinary empty assessment quiet. Limited history alone is not a "
            "blocker: do not post connection-status, empty-results or coverage-disclaimer cards, "
            "and mention what you couldn't read only when it changes what they should do. A "
            "successful connection does not establish source contents, a business outcome or an "
            "unfinished obligation."
        ),
    }
    if mail_reading.readable(reach):
        page = await mail_reading.page(reach, after=now - 7 * 86400, before=None, cursor=None)
        threads: list[dict[str, object]] = []
        seen: set[str] = set()
        for header in page.messages[:8]:
            if not source_authority.permits(reach):
                return None
            if header.thread_id not in seen:
                threads.append(
                    mail_evidence.whole(
                        await mail.read_thread(reach, header.thread_id),
                        account=reach.account,
                        zone=config.rep_timezone(),
                        now=reach.using.clock(),
                    )
                )
                seen.add(header.thread_id)
        context["current_mail_sample"] = threads
        context["sample_is_complete_history"] = False
        context["preview_window_seconds"] = 7 * 86400
        context["preview_limit"] = 8
    return context if source_authority.permits(reach) else None
