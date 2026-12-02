"""Each kind of source a schedule may watch (`ScheduleTrigger.watches`: a public page, a feed, a
Hacker News story or topic, a mailbox, a topic across the web), in one table, `WATCH_KINDS`: how
a run reads it into the snapshot it compares run to run (`routine_monitoring.prepare`), how the
change message names it, what stops a read under way, and the check a save makes that it can be
read (`routine_readiness`). A new kind is its model in `contracts.routines`, a row here and its
name in `tools.routines.TRIGGER_TYPES`."""

import asyncio
import ipaddress
import json
import sqlite3
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from email.utils import parseaddr, parsedate_to_datetime
from typing import Any
from urllib.parse import urlparse

from atlas import config
from atlas.api import web_watch
from atlas.api.contracts.routines import FeedWatch, HackerNewsWatch, MailWatch, PageWatch, WebWatch
from atlas.api.routines import Connection
from atlas.connections import mail
from atlas.connections.reach import Reach, Using, does, reach_bound
from atlas.harness.agent import Clock
from atlas.integrations import hacker_news
from atlas.integrations.cloud_computer import Asker, CloudComputer
from atlas.integrations.cloud_computer_config import whole_cloud_computer
from atlas.integrations.feed_types import Page
from atlas.integrations.mail_types import SearchFields, ThreadSummary, sent_by
from atlas.integrations.providers import Providers
from atlas.integrations.tavily import Tavily, web_search_configured
from atlas.store import connections, event_ownership, public_feeds, tasks
from atlas.tools.untrusted import carries_a_secret

type Watch = dict[str, Any]

# The most a source's snapshot may hold, in characters.
_LARGEST_SNAPSHOT = 256000


@dataclass(frozen=True)
class Reading:
    """What a run reads its watched sources with."""

    database: sqlite3.Connection
    task: tasks.Task
    clock: Clock
    web: Tavily | None
    providers: Providers | None
    computer: CloudComputer | None


def _goes_on() -> str | None:
    return None


@dataclass(frozen=True)
class WatchKind:
    """A kind of watched source. `snapshot` reads it (ValueError, a provider's or the web's error
    when it can't); `named` is how the change message names it; `ready` refuses one a save can't
    read (ValueError saying what to do); `stopped` is why a read under way must stop now (its
    source switched off), None while it may go on."""

    snapshot: Callable[[Reading, Watch], Awaitable[str]]
    named: Callable[[sqlite3.Connection, Watch], str]
    ready: Callable[[Connection, Watch], None]
    stopped: Callable[[], str | None] = _goes_on


def kind_of(watch: Watch) -> WatchKind:
    """The watch's kind; ValueError for one Atlas no longer reads."""
    kind = WATCH_KINDS.get(str(watch.get("kind")))
    if kind is None:
        raise ValueError("This routine watches something Atlas can't read: save it again.")
    return kind


def _sized(snapshot: str) -> str:
    if len(snapshot) > _LARGEST_SNAPSHOT:
        raise ValueError("This monitoring source is too large; choose a narrower source.")
    return snapshot


async def _page_snapshot(reading: Reading, watch: Watch) -> str:
    """A watched page's text, its spacing evened out."""
    if reading.web is None:
        raise ValueError("Set up web reading before this monitor can check its source.")
    pages = await asyncio.wait_for(reading.web.extract([str(watch["url"])], fresh=True), timeout=35)
    page = pages[0]
    if not page.text or not page.text.strip():
        raise ValueError(page.error or "The monitoring source returned no readable content.")
    return _sized(" ".join(page.text.split()))


def _page_ready(_: Connection, watch: Watch) -> None:
    parsed = urlparse(url := PageWatch.model_validate(watch).url)
    host = parsed.hostname or ""
    private = host == "localhost" or "." not in host or host.endswith((".local", ".internal"))
    with suppress(ValueError):
        private = private or not ipaddress.ip_address(host).is_global
    if (
        parsed.scheme != "https"
        or private
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or carries_a_secret(url)
    ):
        raise ValueError(
            "Choose a public HTTPS page to watch, without credentials or query tokens."
        )
    if not web_search_configured():
        raise ValueError("Set up web reading before confirming a web watch.")


async def _hacker_news_snapshot(reading: Reading, watch: Watch) -> str:
    """A Hacker News story's or topic's evidence as Hacker News answers it."""
    source = HackerNewsWatch.model_validate(watch)
    providers = reading.providers
    if not config.public_research_enabled("hacker_news") or providers is None:
        raise ValueError("Enable Hacker News before checking this monitor.")
    result = await (
        hacker_news.story(providers.public_http, source.value, source.limit)
        if source.story_or_topic == "story"
        else hacker_news.search(
            providers.public_http,
            source.value,
            source.limit,
            after=int(reading.clock().timestamp() - source.lookback_seconds),
        )
    )
    if result.get("problems"):
        raise ValueError("Hacker News evidence is partial; the previous comparison is retained.")
    if not config.public_research_enabled("hacker_news"):
        raise ValueError("Hacker News was disabled during this check.")
    return _sized(json.dumps(result, sort_keys=True, ensure_ascii=False))


def _hacker_news_named(_: sqlite3.Connection, watch: Watch) -> str:
    source = HackerNewsWatch.model_validate(watch)
    return f'Hacker News ({source.story_or_topic} "{source.value}")'


def _hacker_news_ready(_: Connection, watch: Watch) -> None:
    source = HackerNewsWatch.model_validate(watch)
    if not config.public_research_enabled("hacker_news"):
        raise ValueError("Enable Hacker News before confirming this watch.")
    if source.story_or_topic == "story":
        hacker_news.item_id(source.value)
    elif not source.value.strip():
        raise ValueError("Select a nonblank Hacker News topic.")


def _hacker_news_stopped() -> str | None:
    return None if config.public_research_enabled("hacker_news") else "Hacker News was disabled."


async def _feed_snapshot(reading: Reading, watch: Watch) -> str:
    """A public feed's title and entries, read on the cloud computer, which answers an unchanged
    feed with the entries it kept."""
    identity, task, database = str(watch["feed_id"]), reading.task, reading.database
    computer = whole_cloud_computer(reading.computer)
    if computer is None:
        raise ValueError("The selected public feed needs the isolated cloud computer.")
    feed = public_feeds.find(database, identity)

    def guard() -> None:
        if not tasks.owned(database, task, now=reading.clock().timestamp()):
            raise ValueError("The feed check lost its execution ownership.")
        public_feeds.find(database, identity)

    page = await computer.feed(
        feed.url,
        feed.etag,
        feed.last_modified,
        Asker(task.session_id, task.trigger, task.id, task.epoch, guard),
    )
    guard()
    if page.unchanged:
        if feed.snapshot is None:
            raise ValueError("An unchanged feed has no retained baseline.")
        previous = Page.model_validate_json(feed.snapshot)
        page.entries, page.title, page.truncated = (
            previous.entries,
            previous.title,
            previous.truncated,
        )
    snapshot = json.dumps(
        {
            "url": feed.url,
            "title": page.title,
            "entries": [entry.model_dump() for entry in page.entries],
            "truncated": page.truncated,
        },
        sort_keys=True,
    )
    if len(snapshot) > _LARGEST_SNAPSHOT:
        raise ValueError("The public feed comparison is too large; choose a narrower feed.")
    public_feeds.observed(
        database,
        feed,
        task,
        reading.clock().timestamp(),
        page.observed_at,
        page.etag,
        page.last_modified,
        page.model_dump_json(),
    )
    return snapshot


def _feed_named(database: sqlite3.Connection, watch: Watch) -> str:
    try:
        return "The feed " + public_feeds.find(database, str(watch["feed_id"])).url
    except ValueError:
        return "The feed"


def _feed_ready(connection: Connection, watch: Watch) -> None:
    public_feeds.find(connection.database, FeedWatch.model_validate(watch).feed_id)
    if whole_cloud_computer(connection.accounts.cloud_computer) is None:
        raise ValueError("Set up the cloud computer before watching a public feed.")


# How many of a mailbox's newest messages from whom a mail watch watches it compares, and how many
# of its newest threads it looks through for them: a reply the user makes in an older thread moves
# that thread up, so more are looked through than kept.
_NEWEST_MAIL = 5
_THREADS_LOOKED_THROUGH = 2 * _NEWEST_MAIL


@dataclass(frozen=True)
class _Received:
    """A message the mailbox received from whom a mail watch watches, as its snapshot holds it."""

    thread: str
    subject: str
    sender: str
    date: str


async def _mail_snapshot(reading: Reading, watch: Watch) -> str:
    """A watched mailbox's newest messages received from anyone the watch's `sent_by` names (any
    sender when it names none), newest first: each one's thread, subject, sender and date, so new
    mail in a new thread or an old one is a change, and mail the user sends (Atlas's sends from
    their mailbox among it) is none. The sender is matched by code, as an event routine's
    `sent_by` is (`event_ownership.sent_by_matches`)."""
    source = MailWatch.model_validate(watch)
    providers = reading.providers
    using = Using(reading.database, providers, reading.clock) if providers is not None else None
    reach = reach_bound(using, source.connection_id) if using is not None else None
    if reach is None or not reach.does("mail"):
        raise ValueError("The watched mailbox isn't connected: connect it again on Connectors.")
    account = reach.account

    def watched(sender: str) -> bool:
        if sent_by(sender, account):
            return False
        name, address = parseaddr(sender)
        return not source.sent_by or event_ownership.sent_by_matches(
            source.sent_by, [name], [address]
        )

    found: dict[str, _Received] = {}
    for sender in source.sent_by or [None]:
        threads = await mail.search(
            reach, SearchFields(sender=sender), limit=_THREADS_LOOKED_THROUGH
        )
        for thread in threads:
            if thread.thread_id not in found and (
                newest := await _newest_received(reach, thread, watched)
            ):
                found[thread.thread_id] = newest
    newest_first = sorted(found.values(), key=lambda each: (_sent_at(each.date), each.thread))
    return json.dumps(
        [
            {"thread": each.thread, "subject": each.subject, "from": each.sender, "date": each.date}
            for each in reversed(newest_first[-_NEWEST_MAIL:])
        ],
        sort_keys=True,
        ensure_ascii=False,
    )


async def _newest_received(
    reach: Reach, thread: ThreadSummary, watched: Callable[[str], bool]
) -> _Received | None:
    """The thread's newest message from whom the watch watches, None when it holds none. The
    thread's summary names its newest message; only when someone else sent that one (the user's
    reply, say) is the thread read for an earlier one."""
    if watched(thread.sender):
        return _Received(thread.thread_id, thread.subject, thread.sender, thread.date)
    messages = (await mail.read_thread(reach, thread.thread_id)).sent()
    for message in reversed(messages):
        if watched(message.sender):
            return _Received(thread.thread_id, thread.subject, message.sender, message.date)
    return None


def _sent_at(date: str) -> float:
    """When a message's date says it was sent: a Date header (Gmail's) or an ISO instant
    (Outlook's received time); 0 when it says neither."""
    try:
        return parsedate_to_datetime(date).timestamp()
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(date).timestamp()
    except ValueError:
        return 0.0


def _mail_named(database: sqlite3.Connection, watch: Watch) -> str:
    source = MailWatch.model_validate(watch)
    found = connections.find_connection(database, source.connection_id)
    mailbox = found.address if found else "a mailbox"
    senders = f" from {', '.join(source.sent_by)}" if source.sent_by else ""
    return f"Mail in {mailbox}{senders}"


def _mail_ready(connection: Connection, watch: Watch) -> None:
    found = connections.find_connection(
        connection.database, MailWatch.model_validate(watch).connection_id
    )
    if found is None or not does(found, "mail"):
        raise ValueError("Choose a connected Gmail or Outlook account's id to watch.")


async def _web_snapshot(reading: Reading, watch: Watch) -> str:
    """The newest findings of the watch's Perplexity monitor (`web_watch.snapshot`)."""
    monitors = reading.providers.web_monitors if reading.providers is not None else None
    if monitors is None:
        raise ValueError("Set up web watching before this routine can check the web.")
    source = WebWatch.model_validate(watch)
    return _sized(await web_watch.snapshot(reading.database, reading.task, monitors, source))


def _web_ready(connection: Connection, watch: Watch) -> None:
    # Only the engine's own accounts carry its providers (a save in a chat or on Routines, a run's
    # admission); a caller with none can't watch the web.
    providers: object = getattr(connection.accounts, "providers", None)
    web_watch.check(
        WebWatch.model_validate(watch),
        providers.web_monitors if isinstance(providers, Providers) else None,
    )


WATCH_KINDS: dict[str, WatchKind] = {
    "page": WatchKind(
        snapshot=_page_snapshot,
        named=lambda _, watch: str(watch.get("url")),
        ready=_page_ready,
    ),
    "feed": WatchKind(snapshot=_feed_snapshot, named=_feed_named, ready=_feed_ready),
    "hacker_news": WatchKind(
        snapshot=_hacker_news_snapshot,
        named=_hacker_news_named,
        ready=_hacker_news_ready,
        stopped=_hacker_news_stopped,
    ),
    "mail": WatchKind(snapshot=_mail_snapshot, named=_mail_named, ready=_mail_ready),
    "web": WatchKind(
        snapshot=_web_snapshot,
        named=lambda _, watch: f'The web for "{watch.get("query")}"',
        ready=_web_ready,
    ),
}
