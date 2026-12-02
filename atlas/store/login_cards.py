"""Login cards (GLOSSARY: Login card; .scratch/cloud-computer-grok/spec.md, Routines and logins):
the Atlas card a routine's, Atlas's own or an event's run leaves on Approvals when a site's sign-in
ran out and saved sign-ins don't pass it. Such a run never fills a Vault secret or shows a Secure
Form itself, and never waits: it leaves the card and finishes the rest of its work.

There is one open card for each routine and site (`key`: the routine whose run left it, 'atlas'
for Atlas's own work, and the site's origin); a later run while it is open reuses it. Only the
user's Dismiss holds off a new one, and only for `DISMISS_HOLDS` or until the routine changes; its
work stopped any other way (the user's Stop, Atlas withdrawing it) leaves a new card next time.
Dismissing the card's Secure Form is the card's Dismiss too.
The card's own work is a sign-in run (toolset `sign_in`) on the cloud computer. It waits on the
user (`waits.LOGIN_CARD`) and starts only when they act on the card (its Continue, kept as the
run's direction `CONTINUED`), so the page it opens and the Secure Form's fields it checks are the
live ones; with the user there, it fills a login the Vault holds for the site first, as Grok Bot's
chat does when its routine wakes it, then asks for the login with the Secure Form, or hands them
the Screen (docs/adr/2026-11-15-a-login-cards-sign-in-fills-the-saved-login-first.md). Once the
page shows the site signed in, the run says so (`ReportSignedIn`, kept by `mark_signed_in`); only
when that work then finishes does the card leave Approvals (`signed_in`), and the routine's next
run starts signed in through saved sign-ins.
A sign-in run that finishes without saying so leaves its card, its result saying why."""

import sqlite3
import uuid
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from atlas.store import execution_cards, notifications, routines, sessions, tasks, waits
from atlas.store.db import transaction
from atlas.web_origins import web_address, web_origin

# The routine scope of a card left by work no routine owns.
ATLAS = "atlas"
# What a card's sign-in work runs with: the browser, a saved login, the Secure Form and the Screen
# hand-off.
TOOLSET = "sign_in"
# The direction the user's Continue on the card gives its sign-in work: the record that they are
# there, which a Vault fill needs (`tools.users_chat.user_is_there`).
CONTINUED = "The user pressed Continue on the login card and is there to sign in."
# How long the user's Dismiss holds off a new card for the same routine and site, in seconds: a
# day, so a login the user set aside comes back once, the next day's run, rather than never.
DISMISS_HOLDS = 24 * 60 * 60

type Left = Literal["left", "open", "dismissed"]


@dataclass(frozen=True)
class LoginCard:
    task_id: str
    # What happened to this run's ask: a new card, the open one reused, or the user's Dismiss.
    left: Left
    # The site's origin, such as https://app.acme.com.
    origin: str


def key(routine: str, origin: str) -> str:
    """The card's key: its routine scope and site, as its Atlas card's origin id."""
    return f"login:{routine}:{origin}"


def leave(database: sqlite3.Connection, work: tasks.Task, address: str, *, now: float) -> LoginCard:
    """Leave the login card for the site of `address` (an http(s) sign-in page) for the routine
    `work`'s card belongs to: none while the user's Dismiss of the last holds it off (less than
    `DISMISS_HOLDS` ago, the routine unchanged since), the open one reused while its work goes on,
    else a new card waiting for the user to start its sign-in. Only the address's plain form
    (`web_address`: origin and path) is kept and given to the card's sign-in run, so nothing written
    into it becomes that run's words. ValueError for an address that isn't a website's."""
    address = web_address(address)
    if not address:
        raise ValueError("Give the sign-in page's address as written in the address bar.")
    origin = web_origin(address)
    card_id = execution_cards.owning_card(database, work.id, discussions=False)
    card = execution_cards.find(database, card_id) if card_id else None
    routine = card.routine_id if card and card.routine_id else ATLAS
    named = routines.find(database, routine) if routine != ATLAS else None
    revision = named.revision if named else None
    with transaction(database):
        newest = database.execute(
            "SELECT task_id,routine_revision FROM login_cards WHERE routine=? AND origin=? "
            "ORDER BY left_at DESC,rowid DESC LIMIT 1",
            (routine, origin),
        ).fetchone()
        if newest:
            last, left_at_revision = str(newest[0]), newest[1]
            dismissed_at = _dismissed_at(database, last)
            if (
                dismissed_at is not None
                and now - dismissed_at < DISMISS_HOLDS
                and left_at_revision == revision
            ):
                return LoginCard(last, "dismissed", origin)
            going = tasks.find(database, last)
            if going is not None and not tasks.terminal(going) and dismissed_at is None:
                return LoginCard(last, "open", origin)
        left = _left(database, routine, revision, origin, address, now)
        return LoginCard(left, "left", origin)


def mark_signed_in(database: sqlite3.Connection, task_id: str, *, now: float) -> bool:
    """Keep that the login card whose sign-in work is `task_id` saw its site signed in; False,
    changing nothing, when `task_id` is no login card's work."""
    with transaction(database):
        marked = database.execute(
            "UPDATE login_cards SET signed_in_at=? WHERE task_id=?", (now, task_id)
        ).rowcount
    return bool(marked)


def signed_in(database: sqlite3.Connection) -> list[str]:
    """Each login card whose sign-in work finished after reporting the site signed in
    (`mark_signed_in`), or after the user dismissed its Secure Form, leaves Approvals, its notices
    settled. A run that finished without either keeps its card. The cards that left, by id."""
    with transaction(database):
        done = [
            str(row[0])
            for row in database.execute(
                "SELECT l.task_id FROM login_cards l JOIN tasks t ON t.id=l.task_id "
                "JOIN execution_cards c ON c.task_id=l.task_id "
                "WHERE t.status='completed' AND c.visible=1 AND (l.signed_in_at IS NOT NULL "
                f"OR EXISTS ({_FORM_DECLINED}))"
            )
        ]
        for card_id in done:
            execution_cards.hide(database, card_id)
        if done:
            notifications.settle(database, done)
    return done


# The card `l`'s sign-in work last asked with a Secure Form the user dismissed, and never saw the
# site signed in after.
_FORM_DECLINED = (
    "SELECT 1 FROM secure_forms f WHERE f.task_id=l.task_id AND f.state='declined' "
    "AND l.signed_in_at IS NULL AND f.asked_at=(SELECT max(asked_at) FROM secure_forms "
    "WHERE task_id=l.task_id)"
)


def _dismissed_at(database: sqlite3.Connection, card_id: str) -> float | None:
    """When the user dismissed the card, or the Secure Form its sign-in last asked with, while it
    stays dismissed; None for one they didn't (Atlas withdrawing it is no Dismiss of theirs)."""
    row = database.execute(
        "SELECT d.dismissed_at FROM card_dismissals d "
        "JOIN execution_attention e ON e.task_id=d.card_id "
        "WHERE d.card_id=? AND d.card='atlas' AND e.declined=1 AND d.withdrawn_reason IS NULL",
        (card_id,),
    ).fetchone()
    if row:
        return float(row[0])
    form = database.execute(
        "SELECT f.settled_at FROM login_cards l JOIN secure_forms f ON f.task_id=l.task_id "
        f"WHERE l.task_id=? AND EXISTS ({_FORM_DECLINED}) AND f.state='declined' "
        "ORDER BY f.asked_at DESC LIMIT 1",
        (card_id,),
    ).fetchone()
    return float(form[0]) if form and form[0] is not None else None


def _left(
    database: sqlite3.Connection,
    routine: str,
    revision: int | None,
    origin: str,
    address: str,
    now: float,
) -> str:
    """A new card, its earlier ones for the routine and site off Approvals, and its sign-in work
    waiting for the user's Continue; in the caller's transaction."""
    site = urlsplit(origin).hostname or origin
    named = routines.find(database, routine) if routine != ATLAS else None
    whose = f" for {named.name}" if named else ""
    title = f"Sign in to {site}{whose}"
    asks = (
        f"Atlas needs you to sign in to {site}{whose}. Continue opens its sign-in page on the "
        "cloud computer and asks you for the login, or hands you the Screen."
    )
    words = _instruction(site, address, named.name if named else None)
    session_id = uuid.uuid4().hex
    sessions.create_session(database, session_id, source="event", model="", now=now)
    message_id = sessions.add_message(
        database, session_id, sessions.Message("user", words), now=now
    )
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction=words,
        trigger="event",
        toolset=TOOLSET,
        owner="atlas",
        now=now,
    )
    for earlier in database.execute(
        "SELECT task_id FROM login_cards WHERE routine=? AND origin=?", (routine, origin)
    ).fetchall():
        execution_cards.hide(database, str(earlier[0]))
    # Before the card, whose words come with it.
    execution_cards.status_card(database, task.id)
    database.execute(
        "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,origin_id,"
        "communication) VALUES(?,NULL,?,?,'follow',?,?)",
        (task.id, title, now, key(routine, origin), asks),
    )
    database.execute(
        "INSERT INTO routine_progress(task_id,progress_json,quiet) VALUES(?,'{}',1)", (task.id,)
    )
    database.execute(
        "INSERT INTO login_cards(task_id,routine,origin,address,left_at,routine_revision) "
        "VALUES(?,?,?,?,?,?)",
        (task.id, routine, origin, address, now, revision),
    )
    database.execute(
        "UPDATE tasks SET status='waiting',wait_reason=?,owner=NULL,lease_until=0 WHERE id=?",
        (waits.LOGIN_CARD, task.id),
    )
    notifications.record(database, task.id, now)
    return task.id


def _instruction(site: str, address: str, routine: str | None) -> str:
    whose = f'The routine "{routine}"' if routine else "Atlas's own work"
    return (
        f"{whose} found the sign-in to {site} has run out. Sign the user in there on the cloud "
        f"computer so later runs start signed in. Open {address}. If the page shows the user "
        "signed in already, call ReportSignedIn and say so in one sentence. Otherwise, if "
        "ListVaultEntries lists a login saved for this site, fill it with FillVaultLogin; if it "
        "lists none, or that login doesn't sign the user in, ask the user for the login with "
        "RequestUserForm (login true, each field named from a fresh snapshot). Once it is filled, "
        "press the page's own sign-in button and read the page; ask with RequestUserForm for a "
        "code or any next step. If the form can't fill the page, hand the "
        "user the Screen with RequestTakeOver (reason auth). Once the page shows the user "
        "signed in, call ReportSignedIn, then finish with one sentence. If they can't be "
        "signed in, or they dismiss the form, finish with one sentence saying why, without "
        "ReportSignedIn."
    )
