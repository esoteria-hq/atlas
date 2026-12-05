"""Approval cards and their status changes: pending, then dismissed, or sending and then sent,
failed or unknown (a sent Sales quote's outcome later becomes its receipt). Each change is one
compare-and-swap, so a card is acted on at most once."""

import json
import sqlite3
import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal, cast

from atlas.card_kinds import CardKind, facts
from atlas.store import card_cancellations, card_expiries, runs
from atlas.store.db import transaction
from atlas.store.lifecycles import APPROVALS, CardStatus
from atlas.tool_names import current_arguments, current_name
from atlas.work_areas import WorkArea

type JsonObject = dict[str, Any]
# How the rep decided a card: a click, a word through Compose, or their typed "send it" while its
# draft card showed (`tools.typed_yes`); automatic scoped execution keeps None, never invents a
# click.
type DecidedBy = Literal["pressed", "spoken", "typed"]
type LitBy = Literal["arrival", "opened", "drafted"]


def proposed_by(task_id: str, statuses: Sequence[CardStatus] = APPROVALS.group("in_play")) -> str:
    """SQL that is true while the task whose id is the SQL expression `task_id` proposed a card
    (bound in `action_reviews`) now in one of `statuses`: the one way every task query asks
    whether its work still has a card in play."""
    listed = ",".join(f"'{status}'" for status in statuses)
    return (
        "EXISTS (SELECT 1 FROM action_reviews r JOIN approvals a ON a.id=r.card_id "
        f"WHERE r.task_id={task_id} AND a.status IN ({listed}))"
    )


@dataclass(frozen=True)
class Card:
    id: str
    session_id: str
    tool_call_id: str
    # None for a browser.send card, which acts on the cloud computer, not in a connection.
    connection_id: str | None
    # The account's address, or for a browser.send card the site's host.
    account: str
    kind: CardKind
    payload: JsonObject
    # What Atlas proposed, when the rep edited it before approving.
    proposed_payload: JsonObject | None
    summary: str
    status: CardStatus
    problem: str | None
    result_id: str | None
    # Where the rep can see what was done, such as the posted Slack message's link.
    result_link: str | None
    # What its execution did, such as a spend's words and the credits it spent.
    outcome: JsonObject | None
    created_at: float
    decided_at: float | None
    # None when nobody decided it by hand (Atlas withdrew it, Link's Allow paid it) or it waits.
    decided_by: DecidedBy | None = None
    # The version before the rep's last change in words, which Undo puts back; None otherwise.
    revised_from: JsonObject | None = None
    # The line Atlas wrote of what it does and why, as checked (`card_headings`); None when
    # Atlas gave none.
    heading: str | None = None
    content_revision: int = 1
    state_revision: int = 1
    decided_lit: LitBy | None = None
    proposed_run_id: str | None = None
    # The work area its own rules gave it when it was made (`work_area_rules.card_made`); None
    # when they gave none, and its chat's area is its.
    area: WorkArea | None = None

    @property
    def edited(self) -> bool:
        return self.proposed_payload is not None

    @property
    def request_provider(self) -> str | None:
        """The provider whose API a request card calls; None for any other kind."""
        return facts(self.kind).request_provider

    def reworded_fields(self) -> dict[str, str]:
        """A browser.send card's text fields the rep reworded before approving: label -> their
        words."""
        before = {
            field["label"]: field["value"]
            for field in (self.proposed_payload or self.payload).get("fields", [])
        }
        return {
            str(field["label"]): str(field["value"])
            for field in self.payload.get("fields", [])
            if before.get(field["label"]) != field["value"]
        }

    def edited_fields(self) -> list[str]:
        """What the rep changed before approving, such as ["body", "subject"]."""
        if self.proposed_payload is None:
            return []
        before = self.proposed_payload
        return sorted(
            name
            for name in self.payload
            if name not in _WORKED_OUT and before.get(name) != self.payload[name]
        )


# Payload fields Atlas works out from the rep's edits, never edited themselves.
_WORKED_OUT = frozenset({"changed", "estimated_credits"})

_COLUMNS = (
    "id, session_id, tool_call_id, connection_id, account, kind, payload, proposed_payload,"
    " summary, status, problem, result_id, result_link, outcome, created_at, decided_at,"
    " decided_by, revised_from, heading, content_revision, state_revision,"
    " decided_lit, proposed_run_id, area"
)


def create_card(
    database: sqlite3.Connection,
    *,
    session_id: str,
    tool_call_id: str,
    connection_id: str | None,
    account: str,
    kind: CardKind,
    payload: JsonObject,
    summary: str,
    now: float,
    picture: str | None = None,
    card_id: str | None = None,
) -> Card:
    """A pending card; `picture` (a JPEG, base64) is a browser.send card's, read apart from it
    with `card_picture`. `card_id` is its id when the caller needed one before making it (a
    purchase's spend request is keyed by it); a new one otherwise."""
    card_id = card_id or uuid.uuid4().hex
    running = runs.current.get()
    run_id = running.id if running and running.session_id == session_id else None
    with transaction(database):
        database.execute(
            "INSERT INTO approvals (id, session_id, tool_call_id, connection_id, account, kind,"
            " payload, summary, created_at, picture) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                card_id,
                session_id,
                tool_call_id,
                connection_id,
                account,
                kind,
                json.dumps(payload),
                summary,
                now,
                picture,
            ),
        )
        if run_id is not None:
            # The run that drafted it, which a Compose press's spoken yes must be (`lit` drafted).
            database.execute(
                "UPDATE approvals SET proposed_run_id = ? WHERE id = ?", (run_id, card_id)
            )
    card = find_card(database, card_id)
    assert card is not None
    # Here, not at the top: the rules read the Rolodex and card recipients, which import this.
    from atlas.store import work_area_rules

    return replace(card, area=work_area_rules.card_made(database, card))


def set_heading(database: sqlite3.Connection, card_id: str, heading: str) -> None:
    """Give the card its heading, once: one it has already is kept."""
    with transaction(database):
        database.execute(
            "UPDATE approvals SET heading = ? WHERE id = ? AND heading IS NULL", (heading, card_id)
        )


def move_to_session(database: sqlite3.Connection, card_id: str, session_id: str) -> None:
    """Show the waiting card `card_id` in `session_id`'s chat: a computerUse Subagent's website
    card, which waits where the user is, its parent's chat."""
    database.execute(
        "UPDATE approvals SET session_id = ? WHERE id = ? AND status = 'pending'",
        (session_id, card_id),
    )


def find_card(database: sqlite3.Connection, card_id: str) -> Card | None:
    row = database.execute(f"SELECT {_COLUMNS} FROM approvals WHERE id = ?", (card_id,)).fetchone()
    return None if row is None else _card(row)


def find_cards(database: sqlite3.Connection, card_ids: Sequence[str]) -> list[Card]:
    """The existing named cards in requested order, read in bounded batches."""
    found: dict[str, Card] = {}
    for start in range(0, len(card_ids), 500):
        batch = card_ids[start : start + 500]
        marks = ",".join("?" for _ in batch)
        rows = database.execute(
            f"SELECT {_COLUMNS} FROM approvals WHERE id IN ({marks})",
            batch,
        )
        for row in rows:
            card = _card(row)
            found[card.id] = card
    return [found[card_id] for card_id in card_ids if card_id in found]


def card_picture(database: sqlite3.Connection, card_id: str) -> str | None:
    """The card's picture (a JPEG, base64); None when it has none or there is no such card."""
    row = database.execute("SELECT picture FROM approvals WHERE id = ?", (card_id,)).fetchone()
    return None if row is None else row[0]


def cards_of_session(database: sqlite3.Connection, session_id: str) -> list[Card]:
    """The session's cards, oldest first."""
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM approvals WHERE session_id = ? ORDER BY created_at, rowid",
        (session_id,),
    ).fetchall()
    return [_card(row) for row in rows]


def cards_of_call(database: sqlite3.Connection, session_id: str, tool_call_id: str) -> list[Card]:
    """The cards one tool call of `session_id` proposed, oldest first, wherever they wait: a
    Subagent's card can wait in its root's chat, where the user is (an Auto Review card, a
    computerUse Subagent's website card), still bound to the Subagent's task."""
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM approvals WHERE tool_call_id = ? AND (session_id = ? OR id IN"
        " (SELECT r.card_id FROM action_reviews r JOIN tasks t ON t.id = r.task_id"
        " WHERE t.session_id = ?)) ORDER BY created_at, rowid",
        (tool_call_id, session_id, session_id),
    ).fetchall()
    return [_card(row) for row in rows]


def waiting_cards(database: sqlite3.Connection) -> list[Card]:
    """Every card waiting for the rep's decision, whichever session proposed it, newest first."""
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM approvals WHERE status = 'pending'"
        " ORDER BY created_at DESC, rowid DESC"
    ).fetchall()
    return [_card(row) for row in rows]


@dataclass(frozen=True)
class ListSpend:
    """A spend on a prospect list (a `credits.spend` card naming its `list_id`) waiting on the
    user's yes (`pending`) or under way (`sending`): what `work` its payload does."""

    card_id: str
    list_id: str
    work: str
    status: Literal["pending", "sending"]


def list_spends(database: sqlite3.Connection) -> list[ListSpend]:
    """Every spend on a prospect list waiting on the user or under way, oldest first."""
    rows = database.execute(
        "SELECT id, json_extract(payload, '$.list_id'), json_extract(payload, '$.work'), status"
        " FROM approvals WHERE kind = 'credits.spend' AND status IN ('pending', 'sending')"
        " AND json_extract(payload, '$.list_id') IS NOT NULL ORDER BY created_at, rowid"
    ).fetchall()
    return [ListSpend(str(i), str(listed), str(work), status) for i, listed, work, status in rows]


def recent_actions(database: sqlite3.Connection) -> list[Card]:
    """In-flight actions and the latest fifty settled receipts, retained across reconnects."""
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM approvals WHERE status IN {APPROVALS.sql('sending_or_unknown')}"
        f" OR id IN (SELECT id FROM approvals WHERE status NOT IN {APPROVALS.sql('unresolved')} "
        "ORDER BY decided_at DESC, rowid DESC LIMIT 50) ORDER BY decided_at DESC, rowid DESC"
    ).fetchall()
    return [_card(row) for row in rows]


def sent_after_edits(
    database: sqlite3.Connection, kinds: Sequence[CardKind], *, limit: int
) -> list[Card]:
    """Up to `limit` cards of `kinds` the user changed before they were sent (in the editor or in
    words), the one approved last first: `proposed_payload` is Atlas's draft, `payload` what
    went."""
    marks = ",".join("?" * len(kinds))
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM approvals WHERE status = 'sent' AND kind IN ({marks})"
        " AND proposed_payload IS NOT NULL ORDER BY decided_at DESC, rowid DESC LIMIT ?",
        (*kinds, limit),
    ).fetchall()
    return [_card(row) for row in rows]


def slack_sent(database: sqlite3.Connection, connection_id: str, channel_id: str, ts: str) -> bool:
    """Whether Atlas posted the message at `ts` in the conversation `channel_id` through the
    connection: a sent `slack.send` card that went there (its channel, or for a DM opened on its
    Send, its link) and posted at `ts`."""
    rows = database.execute(
        "SELECT payload, result_link FROM approvals WHERE connection_id = ? AND kind = 'slack.send'"
        " AND status = 'sent' AND result_id = ?",
        (connection_id, ts),
    ).fetchall()
    return any(
        json.loads(payload)["destination"].get("channel_id") == channel_id
        or f"/archives/{channel_id}/" in (link or "")
        for payload, link in rows
    )


def settled_cards(database: sqlite3.Connection, connection_id: str, kind: CardKind) -> list[Card]:
    """The connection's cards of `kind` that ran and have an outcome, the one approved last
    first."""
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM approvals WHERE connection_id = ? AND kind = ?"
        " AND outcome IS NOT NULL ORDER BY decided_at DESC, rowid DESC",
        (connection_id, kind),
    ).fetchall()
    return [_card(row) for row in rows]


# What Atlas proposed, kept unless the new payload (bound to its ?) is it again.
_PROPOSED_UNLESS_BACK = (
    "CASE WHEN COALESCE(proposed_payload, payload) = ? THEN NULL"
    " ELSE COALESCE(proposed_payload, payload) END"
)


def start_sending(
    database: sqlite3.Connection,
    card_id: str,
    payload: JsonObject,
    *,
    now: float,
    by: DecidedBy | None = None,
    expected_revision: int | None = None,
    summary: str | None = None,
) -> Card | None:
    """Approve a pending card with `payload` (the rep's edits applied): it is now `sending`,
    named by `summary` when given (`approvals.card_summaries`). None, changing nothing, when the
    card isn't pending."""
    return _swap(
        database,
        card_id,
        "UPDATE approvals SET status = 'sending', decided_at = ?, decided_by = ?, payload = ?,"
        " decided_lit = CASE WHEN ? = 'spoken' THEN decided_lit ELSE NULL END,"
        f" proposed_payload = {_PROPOSED_UNLESS_BACK}, revised_from = NULL,"
        " summary = COALESCE(?, summary)"
        " WHERE id = ? AND status = 'pending'"
        " AND (? IS NULL OR content_revision = ?)",
        (
            now,
            by,
            json.dumps(payload),
            by,
            json.dumps(payload),
            summary,
            card_id,
            expected_revision,
            expected_revision,
        ),
    )


def revise(
    database: sqlite3.Connection,
    card_id: str,
    payload: JsonObject,
    *,
    expected_revision: int | None = None,
    summary: str | None = None,
    before: JsonObject | None = None,
) -> Card | None:
    """A waiting card rewritten as the rep asked in words: `payload` is what it shows now, named
    by `summary` when given, what Atlas proposed is kept, and so is the version before, for
    `undo_revise`: `before` when the rewrite started from the user's unsent edits, else the
    stored one. None, changing nothing, when the card isn't pending."""
    shown = json.dumps(payload)
    started = json.dumps(before) if before is not None else None
    return _swap(
        database,
        card_id,
        f"UPDATE approvals SET revised_from = COALESCE(?, payload), payload = ?,"
        f" proposed_payload = {_PROPOSED_UNLESS_BACK}, summary = COALESCE(?, summary)"
        " WHERE id = ? AND status = 'pending' AND (? IS NULL OR content_revision = ?)",
        (started, shown, shown, summary, card_id, expected_revision, expected_revision),
    )


def change_waiting(
    database: sqlite3.Connection,
    card_id: str,
    payload: JsonObject,
    *,
    expected_revision: int | None = None,
    summary: str | None = None,
) -> Card | None:
    """A waiting card changed in place by an edit on the card itself (a Quote card's months):
    `payload` is what it shows now, named by `summary` when given, what Atlas proposed is kept,
    and it is still pending. None, changing nothing, when the card isn't pending."""
    shown = json.dumps(payload)
    return _swap(
        database,
        card_id,
        f"UPDATE approvals SET payload = ?, proposed_payload = {_PROPOSED_UNLESS_BACK},"
        " summary = COALESCE(?, summary)"
        " WHERE id = ? AND status = 'pending' AND (? IS NULL OR content_revision = ?)",
        (shown, shown, summary, card_id, expected_revision, expected_revision),
    )


def undo_revise(
    database: sqlite3.Connection,
    card_id: str,
    *,
    expected_revision: int | None = None,
    summary: str | None = None,
) -> Card | None:
    """The waiting card as it was before the rep's last change in words, named by `summary` when
    given. None, changing nothing, when the card isn't pending or has no change to undo."""
    return _swap(
        database,
        card_id,
        "UPDATE approvals SET payload = revised_from, revised_from = NULL,"
        " proposed_payload = CASE WHEN proposed_payload = revised_from THEN NULL"
        " ELSE proposed_payload END, summary = COALESCE(?, summary)"
        " WHERE id = ? AND status = 'pending' AND revised_from IS NOT NULL"
        " AND (? IS NULL OR content_revision = ?)",
        (summary, card_id, expected_revision, expected_revision),
    )


def dismiss(
    database: sqlite3.Connection,
    card_id: str,
    *,
    now: float,
    by: DecidedBy | None = None,
    problem: str | None = None,
) -> Card | None:
    """None, changing nothing, when the card isn't pending. `problem` says why it was set aside,
    when that is more than the rep's no."""
    return _move(
        database,
        card_id,
        "dismissed",
        sources=("pending",),
        sets={
            "decided_at": now,
            "decided_by": by,
            "problem": problem,
            **({"decided_lit": None} if by != "spoken" else {}),
        },
    )


def forget_unseen(database: sqlite3.Connection, card_id: str) -> None:
    """Remove a card made only to be carried out at once and never shown to the user, as if it
    was never made: what Auto Review blocked before it ran."""
    with transaction(database):
        database.execute("DELETE FROM approvals WHERE id = ?", (card_id,))


def undismiss(database: sqlite3.Connection, card_id: str) -> Card | None:
    """A dismissed card waits for the user again, as if never decided: neither expired nor
    cancelled any more, and its next outcome is told to the model afresh. None, changing
    nothing, when it isn't dismissed."""
    with transaction(database):
        back = _move(
            database,
            card_id,
            "pending",
            sources=("dismissed",),
            sets={
                "decided_at": None,
                "decided_by": None,
                "decided_lit": None,
                "problem": None,
                "reported_at": None,
                "reported_in": None,
            },
        )
        if back is not None:
            card_expiries.forget(database, card_id)
            card_cancellations.forget(database, card_id)
    return back


def finish(
    database: sqlite3.Connection,
    card_id: str,
    status: Literal["sent", "failed", "unknown"],
    *,
    result_id: str | None = None,
    result_link: str | None = None,
    problem: str | None = None,
    outcome: JsonObject | None = None,
) -> Card | None:
    """How the send ended. None, changing nothing, when the card is no longer `sending` (a
    restart already called it unknown)."""
    done = None if outcome is None else json.dumps(outcome)
    return _move(
        database,
        card_id,
        status,
        sources=("sending",),
        sets={
            "result_id": result_id,
            "result_link": result_link,
            "problem": problem,
            "outcome": done,
        },
    )


def wait_again(database: sqlite3.Connection, card_id: str) -> Card | None:
    """A send that never left waits for the user's yes again, as if never decided: its next
    outcome is told to the model afresh. None, changing nothing, when the card isn't `sending`."""
    return _move(
        database,
        card_id,
        "pending",
        sources=("sending",),
        sets={
            "decided_at": None,
            "decided_by": None,
            "decided_lit": None,
            "problem": None,
            "result_id": None,
            "result_link": None,
            "outcome": None,
            "reported_at": None,
            "reported_in": None,
        },
    )


def settle_unknown(
    database: sqlite3.Connection,
    card_id: str,
    status: Literal["sent", "failed"],
    *,
    said: str,
    result_id: str | None = None,
    result_link: str | None = None,
) -> Card | None:
    """How an unknown card's send ended, once Atlas found out itself (`said`, what it saw): a
    failed one says so as its problem too, and the model hears it afresh, though it heard the
    card was unknown. None, changing nothing, when the card isn't unknown (the user said
    first)."""
    return _move(
        database,
        card_id,
        status,
        sources=("unknown",),
        sets={
            "result_id": result_id,
            "result_link": result_link,
            "problem": said if status == "failed" else None,
            "outcome": json.dumps({"said": "Atlas checked: " + said}),
            "reported_at": None,
            "reported_in": None,
        },
    )


def keep_outcome(database: sqlite3.Connection, card_id: str, outcome: JsonObject) -> Card | None:
    """What a done (`sent`) card's work came to once it settled since, such as a Sales quote's
    receipt. None, changing nothing, for a card that isn't done."""
    return _swap(
        database,
        card_id,
        "UPDATE approvals SET outcome = ? WHERE id = ? AND status = 'sent'",
        (json.dumps(outcome), card_id),
    )


def mark_undone(database: sqlite3.Connection, card_id: str, *, now: float) -> Card | None:
    """The user's Undo of what a done (`sent`) card did took, kept in its outcome as when
    (`outcome.undone_at`). None, changing nothing, for a card that isn't done or was undone
    already."""
    return _swap(
        database,
        card_id,
        "UPDATE approvals SET outcome = json_set(COALESCE(outcome, '{}'), '$.undone_at', ?)"
        " WHERE id = ? AND status = 'sent' AND json_extract(outcome, '$.undone_at') IS NULL",
        (now, card_id),
    )


def settle_interrupted(
    database: sqlite3.Connection,
    *,
    unknown: Mapping[CardKind, str],
    other: str,
    carrying_on: Sequence[str] = (),
) -> None:
    """Cards a previous process was still sending: nobody can tell whether they went. `unknown`
    says so for each kind that has its own words (where to check), `other` for any other. Cards
    in `carrying_on` stay `sending`: the new process carries them on."""
    kept = ", ".join("?" for _ in carrying_on)
    sending = f"status = 'sending' AND id NOT IN ({kept})"
    with transaction(database):
        for kind, words in unknown.items():
            database.execute(
                f"UPDATE approvals SET status = 'unknown', problem = ? WHERE {sending}"
                " AND kind = ?",
                (words, *carrying_on, kind),
            )
        database.execute(
            f"UPDATE approvals SET status = 'unknown', problem = ? WHERE {sending}",
            (other, *carrying_on),
        )


def told_in(database: sqlite3.Connection, cards: list[Card], message_id: int) -> None:
    """Record the rep message these cards' outcomes went to the model with."""
    with transaction(database):
        database.executemany(
            "UPDATE approvals SET reported_in = ? WHERE id = ?",
            [(message_id, card.id) for card in cards],
        )


def tell_again_from(database: sqlite3.Connection, session_id: str, message_id: int) -> None:
    """An edit or regenerate takes `message_id` and what follows out of the conversation: the
    outcomes those messages told the model are told again with the next one, and so is what its
    Subagents last told it."""
    with transaction(database):
        database.execute(
            "UPDATE tasks SET parent_told = '' WHERE parent_id IN "
            "(SELECT id FROM tasks WHERE session_id = ?)",
            (session_id,),
        )
        database.execute(
            "UPDATE approvals SET reported_at = NULL, reported_in = NULL"
            " WHERE session_id = ? AND reported_in >= ?",
            (session_id, message_id),
        )


def take_outcomes(database: sqlite3.Connection, session_id: str, *, now: float) -> list[Card]:
    """The session's settled cards the model hasn't heard about yet, marked heard; call it in the
    transaction that stores the rep message they go out with."""
    with transaction(database):
        settled = APPROVALS.group("settled")
        placeholders = ", ".join("?" for _ in settled)
        rows = database.execute(
            f"SELECT {_COLUMNS} FROM approvals WHERE session_id = ? AND reported_at IS NULL"
            f" AND status IN ({placeholders}) ORDER BY decided_at, rowid",
            (session_id, *settled),
        ).fetchall()
        database.executemany(
            "UPDATE approvals SET reported_at = ? WHERE id = ?", [(now, row[0]) for row in rows]
        )
    return [_card(row) for row in rows]


def unheard(database: sqlite3.Connection, session_id: str) -> list[Card]:
    """The session's settled cards the model hasn't heard yet, as `take_outcomes` would take
    them, without marking them heard."""
    settled = APPROVALS.group("settled")
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM approvals WHERE session_id = ? AND reported_at IS NULL"
        f" AND status IN ({', '.join('?' for _ in settled)}) ORDER BY decided_at, rowid",
        (session_id, *settled),
    ).fetchall()
    return [_card(row) for row in rows]


def waiting_in(
    database: sqlite3.Connection, kinds: Collection[CardKind], *, session_id: str | None = None
) -> list[Card]:
    """The cards of `kinds` waiting for the user that `session_id` raised (any session's, when
    None), newest first."""
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM approvals WHERE status='pending' "
        f"AND kind IN ({','.join('?' * len(kinds))}) AND (? IS NULL OR session_id=?) "
        "ORDER BY created_at DESC, rowid DESC",
        (*kinds, session_id, session_id),
    ).fetchall()
    return [_card(row) for row in rows]


def dismissed_since(
    database: sqlite3.Connection, *, since: float = 0.0, kind: CardKind | None = None
) -> list[Card]:
    """The cards dismissed since `since` (of `kind`, when given) and not brought back, newest
    first, however each was: the user's no, Atlas withdrawing it, an email saved to Drafts.
    Which were the user's no is `card_outcomes.dismissed_by_the_user`."""
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM approvals WHERE status='dismissed' "
        "AND decided_at>=? AND (? IS NULL OR kind=?) ORDER BY decided_at DESC, rowid DESC",
        (since, kind, kind),
    ).fetchall()
    return [_card(row) for row in rows]


def sends_since(
    database: sqlite3.Connection, kind: CardKind, connection_id: str | None, since: float
) -> list[Card]:
    """The account's cards of `kind` still waiting, or gone (on their way, sent, or not known
    whether they went) since `since`, newest first: the sends a new card may repeat."""
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM approvals WHERE kind=? AND connection_id IS ? AND ("
        f"status='pending' OR (status IN {APPROVALS.sql('may_have_gone')} "
        "AND COALESCE(decided_at, created_at)>=?)) ORDER BY created_at DESC, rowid DESC",
        (kind, connection_id, since),
    ).fetchall()
    return [_card(row) for row in rows]


def heard(database: sqlite3.Connection, card_id: str, *, now: float) -> None:
    """The model is never told of this card's outcome: another card it is part of tells it (an
    Auto Review card, of the card it holds)."""
    with transaction(database):
        database.execute("UPDATE approvals SET reported_at = ? WHERE id = ?", (now, card_id))


def _swap(
    database: sqlite3.Connection, card_id: str, statement: str, values: tuple[object, ...]
) -> Card | None:
    with transaction(database):
        changed = database.execute(statement, values).rowcount
    return find_card(database, card_id) if changed else None


def _move(
    database: sqlite3.Connection,
    card_id: str,
    to: CardStatus,
    *,
    sources: tuple[CardStatus, ...],
    sets: Mapping[str, object],
) -> Card | None:
    """The card moved from one of `sources` to `to` with `sets` (`APPROVALS.move`); None,
    changing nothing, when it wasn't in one of them."""
    with transaction(database):
        moved = APPROVALS.move(database, card_id, to, sources=sources, sets=sets)
    return find_card(database, card_id) if moved else None


def _card(row: tuple[Any, ...]) -> Card:
    (
        id_,
        session_id,
        tool_call_id,
        connection_id,
        account,
        kind,
        payload,
        proposed,
        summary,
        status,
        problem,
        result_id,
        result_link,
        outcome,
        created_at,
        decided_at,
        decided_by,
        revised_from,
        heading,
        content_revision,
        state_revision,
        decided_lit,
        proposed_run_id,
        area,
    ) = row
    return Card(
        id=id_,
        session_id=session_id,
        tool_call_id=tool_call_id,
        connection_id=connection_id,
        account=account,
        kind=cast(CardKind, kind),
        payload=_named_now(json.loads(payload)),
        proposed_payload=_named_now(json.loads(proposed)) if proposed is not None else None,
        summary=summary,
        status=cast(CardStatus, status),
        problem=problem,
        result_id=result_id,
        result_link=result_link,
        outcome=json.loads(outcome) if outcome is not None else None,
        created_at=created_at,
        decided_at=decided_at,
        decided_by=cast(DecidedBy | None, decided_by),
        revised_from=json.loads(revised_from) if revised_from is not None else None,
        heading=heading,
        content_revision=content_revision,
        state_revision=state_revision,
        decided_lit=cast(LitBy | None, decided_lit),
        proposed_run_id=proposed_run_id,
        area=cast(WorkArea | None, area),
    )


def _named_now(payload: JsonObject) -> JsonObject:
    """A card's payload with the tool it calls, and that call's arguments, named as they are now
    (`atlas.tool_names`): a card made before its tool was renamed runs and reads as the tool now."""
    tool = payload.get("tool")
    if not isinstance(tool, str) or current_name(tool) == tool:
        return payload
    arguments = payload.get("arguments")
    named = {**payload, "tool": current_name(tool)}
    if isinstance(arguments, dict):
        named["arguments"] = current_arguments(tool, cast(JsonObject, arguments))
    return named
