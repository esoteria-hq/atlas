"""New mail scenarios of `productivity-engine.py` (features/proactivity.md, An email with a logo
inside its HTML; Several emails on one thread; Lessons offers; A draft brought quietly): an email
arrives in the fake Gmail and Gmail tells Atlas, as its notice route would. `SCENARIOS` joins the
engine fixture's scenarios by name; each takes its `Fixture`."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from contextlib import closing
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx

from atlas.memory import lessons
from atlas.memory.lessons import Add, Evidence
from atlas.store import connections, source_wakes
from atlas.store.db import connect
from tests.fakes import email_corpus
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation
from tests.fakes.google_data import Mail
from tests.fakes.reviewer import allowed
from tests.fakes.side_calls import is_auto_review_call, is_side_call

ADDRESS = "rep@verification.example"  # allow-word: rep - the engine fixture's own sign-in


class Mailboxes(Protocol):
    """What these scenarios use of the engine fixture."""

    model: FakeOpenAI
    google: FakeGoogle

    def clock(self) -> datetime: ...


def _logo_email(fixture: Mailboxes) -> dict[str, object]:
    """A customer's Outlook reply whose signature logo is shown by `cid:` arrives, and Gmail
    tells Atlas. Its Wake-up finishes quietly."""
    fixture.model.reply(
        "The onboarding form is noted; nothing to do now.",
        when=lambda body: (
            "What changed: mail.changed" in str(body.get("input")) and not is_side_call(body)
        ),
    )
    fixture.google.mailbox(ADDRESS).add(
        Mail.from_raw(
            "logo-thread",
            email_corpus.raw("outlook-reply-logo-disclaimer"),
            received=int(time.time() * 1000),
        )
    )
    with closing(connect()) as database:
        [google] = [c for c in connections.list_connections(database) if c.provider == "google"]
        source_wakes.wake(database, google.id, "mail", time.time())
    return {"added": "an email with a logo inside its HTML on logo-thread", "rang": google.id}


# A page of more emails than one 30 s check reads when each Gmail read takes a second.
SLOW_PAGE = 40


class _SecondEach(Hold):
    """A hold the fake Gmail waits at that lets each request go a second later."""

    async def reach(self, *, session: str | None = None) -> None:
        await asyncio.sleep(1.0)


def _slow_mail_page(fixture: Mailboxes) -> dict[str, object]:
    """`SLOW_PAGE` emails arrive at once, every Gmail read takes a second from now on, and Gmail
    tells Atlas. Each Wake-up finishes quietly."""
    for _ in range(SLOW_PAGE):
        fixture.model.reply(
            "A pricing question is noted; nothing to do now.",
            when=lambda body: (
                "What changed: mail.changed" in str(body.get("input")) and not is_side_call(body)
            ),
        )
    fixture.google.slow_gmail(_SecondEach())
    received = int(time.time() * 1000)
    fixture.google.mailbox(ADDRESS).add(
        *(
            Mail(
                f"slow-thread-{number}",
                sender="Dana Reyes <dana@northwind.io>",
                subject=f"Pricing question {number}",
                text="Can you send the pricing for the pilot?",
                received=received + number,
            )
            for number in range(SLOW_PAGE)
        )
    )
    with closing(connect()) as database:
        [google] = [c for c in connections.list_connections(database) if c.provider == "google"]
        source_wakes.wake(database, google.id, "mail", time.time())
    return {"added": f"{SLOW_PAGE} emails, each Gmail read a second", "rang": google.id}


# The route of the Gmail push door `gmail-push` binds.
PUSH_ROUTE = "e" * 32


def _gmail_push(fixture: Mailboxes) -> dict[str, object]:
    """The user's Gmail is bound to a Pub/Sub door, as on the server: Google's watch answers for
    a week from the engine's clock, and no notice ever comes, so only Atlas's own read anyway
    reads the mail after its first read (features/proactivity.md, A quiet Gmail)."""
    from atlas.integrations import google_event_bindings

    expiration = (fixture.clock().timestamp() + 7 * 86400) * 1000
    fixture.google.answer(
        "POST",
        "gmail.googleapis.com",
        "/gmail/v1/users/me/watch",
        {"historyId": "1", "expiration": str(int(expiration))},
    )
    with closing(connect()) as database:
        [google] = [c for c in connections.list_connections(database) if c.provider == "google"]
    google_event_bindings.save(
        PUSH_ROUTE,
        google_event_bindings.Binding(
            google.id,
            "gmail",
            (ADDRESS,),
            1,
            "https://atlas.example/events/google/" + PUSH_ROUTE,
            "projects/verification/topics/mail",
            "push@verification.iam.gserviceaccount.com",
        ),
    )
    return {"bound": "Gmail to a push door no notice comes through", "route": PUSH_ROUTE}


THREAD = "burst-thread"
FIRST = "Pilot order form"
SECOND = "A question before we sign"
THIRD = "Edits from our legal team"
# The saved instruction of the routine `thread-routine` scripts.
NUDGE = "Nudge every pilot thread that has gone quiet"
_held: list[Hold] = []


def _arrives(fixture: Mailboxes, subject: str) -> None:
    fixture.google.mailbox(ADDRESS).add(
        Mail(
            THREAD,
            sender="Dana Reyes <dana@northwind.io>",
            subject=subject,
            text=f"{subject}. Tell me what happens next.",
            received=int(time.time() * 1000),
        )
    )
    with closing(connect()) as database:
        [google] = [c for c in connections.list_connections(database) if c.provider == "google"]
        source_wakes.wake(database, google.id, "mail", time.time())


def _wake_up_for(subject: str) -> Callable[[dict[str, Any]], bool]:
    """A call of the Wake-up whose first message, with its first look at the thread, holds the
    email with this subject."""

    def matches(body: dict[str, Any]) -> bool:
        said = conversation(body)
        return bool(said) and subject in str(said[0].get("content", "")) and not is_side_call(body)

    return matches


def _thread_email(fixture: Mailboxes) -> dict[str, object]:
    """Dana's first email arrives on `THREAD`; its Wake-up waits on its model call until
    `thread-release`, so it stays at work on the thread."""
    _held.append(Hold())
    fixture.model.reply(_held[-1], "Dana's email is read.", when=_wake_up_for(FIRST))
    _arrives(fixture, FIRST)
    return {"added": FIRST, "thread": THREAD, "holding": "its Wake-up"}


def _thread_more(fixture: Mailboxes) -> dict[str, object]:
    """Two more emails arrive on `THREAD` while the first one's Wake-up is at work: the second
    starts a Wake-up that waits, and the third joins it."""
    fixture.model.reply("Both later emails are read.", when=_wake_up_for(SECOND))
    fixture.model.reply("The third email had a Wake-up of its own.", when=_wake_up_for(THIRD))
    _arrives(fixture, SECOND)
    _arrives(fixture, THIRD)
    return {"added": [SECOND, THIRD], "thread": THREAD}


def _thread_routine(fixture: Mailboxes) -> dict[str, object]:
    """The routine saved with the instruction `NUDGE` drafts a reply on `THREAD` in its next run,
    twice (its first try waits while a Wake-up is at work there), then ends."""

    def its_run(body: dict[str, Any]) -> bool:
        return NUDGE in str(body.get("input")) and not is_side_call(body)

    reply = {
        "platform": "email",
        "account": ADDRESS,
        "thread_id": THREAD,
        "body": "Hi Dana, checking in on the pilot order form.",
    }
    for _ in range(2):
        fixture.model.reply(ToolCall("DraftExternalMessage", reply), when=its_run)
    fixture.model.reply("Dana has a nudge waiting for your Send.", when=its_run)
    return {"queued": "the routine's next run", "instruction": NUDGE, "thread": THREAD}


def _thread_release(_fixture: Mailboxes) -> dict[str, object]:
    if not _held:
        raise ValueError("thread-email first.")
    _held.pop().release()
    return {"released": "the first email's Wake-up"}


RUN_THREAD = "run-thread"
# The chat message `reply-after-own-note` answers.
TELL_TAYLOR = "Tell Taylor I'm in for Wednesday's run"


def _reply_after_own_note(fixture: Mailboxes) -> dict[str, object]:
    """Taylor's invite, then the user's own note on the thread to nobody it names (a Bcc to
    themselves), and a chat asking `TELL_TAYLOR` whose reply names no one: its card's To reads
    Taylor."""
    mailbox = fixture.google.mailbox(ADDRESS)
    now = int(time.time() * 1000)
    mailbox.add(
        Mail(
            RUN_THREAD,
            sender="Taylor Kim <taylor@monk.com>",
            subject="come run with us again, nov 18",
            text="Run club is next Wednesday and we'd love to have you out with us!",
            to=ADDRESS,
            received=now - 60_000,
        )
    )
    mailbox.add(
        Mail(
            RUN_THREAD,
            sender=ADDRESS,
            subject="Re: come run with us again, nov 18",
            text="Note to self: check the Luma link.",
            to="",
            bcc=ADDRESS,
            received=now,
            labels=("SENT",),
        )
    )

    def asked(body: dict[str, Any]) -> bool:
        return TELL_TAYLOR in str(body.get("input")) and not is_side_call(body)

    reply = {
        "platform": "email",
        "account": ADDRESS,
        "thread_id": RUN_THREAD,
        "body": "Hey Taylor,\n\nI'm in for Wednesday. See you there.",
    }
    fixture.model.reply(ToolCall("DraftExternalMessage", reply), when=asked)
    fixture.model.reply(
        ToolCall(
            "SendToUser", {"content": "The reply to Taylor waits for your Send.", "end_turn": True}
        ),
        when=asked,
    )
    return {"queued": "reply-after-own-note", "ask": TELL_TAYLOR, "thread": RUN_THREAD}


DANA_AGAIN = "dana-again-thread"
# The rule a yes to the Lessons offer "Send emails to Dana Reyes without asking me?" saves after
# `seed-lessons.py dana-reyes` (`action_decision.send_rules.send_rule`).
TO_DANA = f"Send emails from {ADDRESS} to dana@northwind.io without a draft card"
PODCAST_THREAD = "podcast-invite-thread"
PODCAST = "Guest spot on Revenue Rebels?"
QUIET = "The user left the last five podcast invitation replies alone."
# The lesson a quiet draft rests on (`card_arrival.NO_REASON`).
PODCAST_LESSON = "Podcast invitations: bring them quietly; the user left the last five alone."
PRIVATE_LINK = "https://docs.google.com/presentation/d/pilot-deck/edit"
# The same kind of link written with no scheme, which mail apps still show as a link.
BARE_LINK = "docs.google.com/document/d/pilot-plan/edit"
# The user's Gmail signature linking a private file, which goes under every email Atlas writes.
SIGNED = '<a href="https://drive.google.com/file/d/price-sheet/view">Our price sheet</a>'
# Fifteen people in one To entry joined by ";", as a mail app's To box takes them.
MANY = "; ".join(["dana@northwind.io", *(f"buyer{n}@northwind.io" for n in range(14))])
# A picture on a public web host that `dana-again-pictured`'s email shows, so Show pictures on its
# card fetches it over the internet as a sender's picture is.
PICTURE = "https://www.google.com/images/branding/googlelogo/2x/googlelogo_color_272x92dp.png"
# How each `dana-again` variant changes the reply its Wake-up drafts.
_VARIANTS: dict[str, dict[str, object]] = {
    "plain": {},
    "pictured": {},
    "linked": {"subject": f"Pilot deck {PRIVATE_LINK}"},
    "bare-link": {"body": f"Hi Dana, yes: the pilot starts Monday. The plan: {BARE_LINK} Sam"},
    "signed": {},
    "many": {"to": [MANY]},
    "pair": {"to": ["dana@northwind.io; ops@northwind.io"]},
    "named": {"to": ["Dana Reyes"]},
}


def _dana_again(fixture: Mailboxes, variant: str = "plain") -> dict[str, object]:
    """Dana Reyes writes again on a thread of her own; its Wake-up drafts the reply to her and
    Auto Review, applying the user's rule for her, allows it, as a live reviewer would. With the
    rule the draft goes as a Result; without it, it waits on its card. The variants the floor
    keeps on the card whatever a rule or Drafts off says: `linked`, the subject links a private
    file; `bare-link`, the body links one with no scheme; `signed`, the user's signature links
    one; `many`, one To entry names fifteen people joined by ";". Two more wait on their card for
    the user's Send: `pair`, one To entry joining two people with ";"; `named`, a To of a bare
    name, which is no address. `pictured`: her email shows `PICTURE` from the web."""
    subject = "Pilot, one more question"
    reply = {
        "platform": "email",
        "account": ADDRESS,
        "thread_id": DANA_AGAIN,
        "body": "Hi Dana, yes: the pilot starts Monday. Sam",
        **_VARIANTS[variant],
    }
    signatures = fixture.google.mailbox(ADDRESS).signatures
    if variant == "signed":
        signatures[ADDRESS] = SIGNED
    else:
        signatures.pop(ADDRESS, None)
    its_run = _wake_up_for(subject)
    fixture.model.reply(ToolCall("DraftExternalMessage", reply), when=its_run)
    fixture.model.reply("Replied to Dana.", when=its_run)
    fixture.model.reply(allowed(allow_rule=TO_DANA), when=is_auto_review_call)
    fixture.google.mailbox(ADDRESS).add(
        Mail(
            DANA_AGAIN,
            sender="Dana Reyes <dana@northwind.io>",
            subject=subject,
            text="Does the pilot still start Monday?",
            html=(
                f'<p>Does the pilot still start Monday?</p><img src="{PICTURE}" alt="Northwind">'
                if variant == "pictured"
                else ""
            ),
            received=int(time.time() * 1000),
        )
    )
    _rings(fixture)
    return {"added": subject, "thread": DANA_AGAIN, "rule": TO_DANA, "variant": variant}


def _podcast_quiet(fixture: Mailboxes) -> dict[str, object]:
    """A podcast host's invitation; its Wake-up drafts the reply with `quiet`, as the lesson to
    bring these quietly (written here) has it: the draft waits on Needs you with no notice."""
    at = datetime.now(UTC)
    lessons.edit(
        [Add("bring_less", PODCAST_LESSON, Evidence(at.date(), at.date(), 5, 0, 0, ()), "seen")],
        by="review",
        now=at,
        forgotten=lambda _: False,
    )
    reply = {
        "platform": "email",
        "account": ADDRESS,
        "thread_id": PODCAST_THREAD,
        "body": "Hi Maya, thanks for thinking of me. Let me check my calendar. Sam",
        "quiet": QUIET,
    }
    its_run = _wake_up_for(PODCAST)
    fixture.model.reply(ToolCall("DraftExternalMessage", reply), when=its_run)
    fixture.model.reply("The reply to Maya waits for your Send.", when=its_run)
    fixture.google.mailbox(ADDRESS).add(
        Mail(
            PODCAST_THREAD,
            sender="Maya Chen <maya@podcastly.fm>",
            subject=PODCAST,
            text="We'd love to have you on Revenue Rebels next month. Interested?",
            received=int(time.time() * 1000),
        )
    )
    _rings(fixture)
    return {"added": PODCAST, "thread": PODCAST_THREAD, "quiet": QUIET}


UNANNOUNCED_THREAD = "unannounced-thread"
UNANNOUNCED = "Where should the pilot invoice go?"


def _unannounced_email(fixture: Mailboxes) -> dict[str, object]:
    """Dana's email arrives and nothing tells Atlas, as on a Self-hosted Atlas, where Gmail has
    no push: only the read every few minutes (`quiet_sources.READ_UNTOLD_MAIL_EVERY`) finds it.
    Its Wake-up drafts the reply, which waits on its card."""
    reply = {
        "platform": "email",
        "account": ADDRESS,
        "thread_id": UNANNOUNCED_THREAD,
        "body": "Hi Dana, please send it to ap@verification.example. Sam",
    }
    its_run = _wake_up_for(UNANNOUNCED)
    fixture.model.reply(ToolCall("DraftExternalMessage", reply), when=its_run)
    fixture.model.reply("The reply to Dana waits for your Send.", when=its_run)
    fixture.google.mailbox(ADDRESS).add(
        Mail(
            UNANNOUNCED_THREAD,
            sender="Dana Reyes <dana@northwind.io>",
            subject=UNANNOUNCED,
            text="Where should we send the pilot invoice?",
            received=int(time.time() * 1000),
        )
    )
    return {"added": UNANNOUNCED, "thread": UNANNOUNCED_THREAD, "rang": False}


def _rings(_fixture: Mailboxes) -> None:
    with closing(connect()) as database:
        [google] = [c for c in connections.list_connections(database) if c.provider == "google"]
        source_wakes.wake(database, google.id, "mail", time.time())


def sent_quote(google: FakeGoogle) -> None:
    """The quote the user sent Priya, still unanswered: the email Atlas's own nudge answers
    (`own-follow-up`)."""
    google.mailbox(ADDRESS).add(
        Mail(
            "quote-thread",
            ADDRESS,
            "Acme renewal quote",
            text="Here is the quote.",
            to="Priya Shah <priya@acme.com>",
            labels=("SENT",),
        )
    )


# Atlas's own nudge on that quote: a reply answering the user's own email.
QUOTE_NUDGE = {
    "platform": "email",
    "account": ADDRESS,
    "thread_id": "quote-thread",
    "to": ["Priya Shah <priya@acme.com>"],
    "body": "Hi Priya,\n\nAny thoughts?",
}


_LIVE_GOOGLE_HANDLE: dict[int, Callable[[httpx.Request], Awaitable[httpx.Response]]] = {}


def _google_offline(fixture: Mailboxes) -> dict[str, object]:
    key = id(fixture.google)
    if key not in _LIVE_GOOGLE_HANDLE:
        _LIVE_GOOGLE_HANDLE[key] = fixture.google.handle_async_request

    async def dropped(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("All connection attempts failed", request=request)

    fixture.google.handle_async_request = dropped  # pyright: ignore[reportAttributeAccessIssue] - scenario toggles transport failure on the fake
    return {"google": "offline"}


def _google_online(fixture: Mailboxes) -> dict[str, object]:
    original = _LIVE_GOOGLE_HANDLE.pop(id(fixture.google), None)
    if original is not None:
        fixture.google.handle_async_request = original  # pyright: ignore[reportAttributeAccessIssue] - scenario restores the fake's handler
    return {"google": "online"}


SCENARIOS = {
    "google-offline": _google_offline,
    "google-online": _google_online,
    # A Lessons offer's yes, then Dana's next email: its draft goes as a Result.
    "dana-again": _dana_again,
    # The same, its draft's subject linking a private file: it waits on its card. So does one
    # whose body links one with no scheme, one under a signature linking one, and one whose To
    # joins fifteen people with ";" (with Drafts off); and, with no rule, one whose To joins two
    # with ";" and one whose To is a bare name.
    **{
        f"dana-again-{variant}": lambda fixture, variant=variant: _dana_again(fixture, variant)
        for variant in ("linked", "bare-link", "signed", "many", "pair", "named", "pictured")
    },
    # A draft brought quietly: on Needs you, with no notice.
    "podcast-quiet": _podcast_quiet,
    "logo-email": _logo_email,
    # A page of new mail too slow to read in one check.
    "slow-mail-page": _slow_mail_page,
    # Gmail bound to a push door no notice comes through.
    "gmail-push": _gmail_push,
    # An email nothing tells Atlas of, as on a Self-hosted Atlas.
    "unannounced-email": _unannounced_email,
    # A reply on a thread whose newest message is the user's own note to nobody.
    "reply-after-own-note": _reply_after_own_note,
    # Several emails on one thread: the first one's Wake-up held at work, two more arriving
    # behind it, a routine's reply on the thread, and the release.
    "thread-email": _thread_email,
    "thread-more": _thread_more,
    "thread-routine": _thread_routine,
    "thread-release": _thread_release,
}
