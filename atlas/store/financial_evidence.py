"""Retained source passages, account-qualified financial identities and current-revision fences."""

import hashlib
import json
import re
import sqlite3
from decimal import Decimal
from typing import cast

from atlas.source_refs import SourceRef, read_sources, sources_json
from atlas.store import connections, tasks
from atlas.store.financial_models import READ_FIELDS, Assessment, Evidence
from atlas.store.financial_numbers import minor_units_in, numbers_in
from atlas.store.financial_words import unspoken
from atlas.tool_names import current_name


def readable(value: object) -> str:
    """Evidence as the financial run reads it and its quotes are checked against: indented JSON
    with every JSON text inside decoded in place, so a passage copied from it matches as is."""
    return json.dumps(_decoded(value), ensure_ascii=False, indent=2)


def _decoded(value: object) -> object:
    if isinstance(value, str):
        try:
            inner: object = json.loads(value)
        except ValueError:
            return value
        # Only a JSON object or list is decoded: a quoted number or word stays the text it is.
        return _decoded(inner) if type(inner) in (dict, list) else value
    if isinstance(value, dict):
        return {k: _decoded(v) for k, v in cast(dict[str, object], value).items()}
    if isinstance(value, list):
        return [_decoded(v) for v in cast(list[object], value)]
    return value


def sources(database: sqlite3.Connection, session: str) -> dict[str, str]:
    seed = database.execute(
        "SELECT seed FROM financial_cards WHERE session_id=?", (session,)
    ).fetchone()
    found = {"card": readable(seed[0])} if seed else {}
    found.update(
        dict(
            database.execute(
                "SELECT call_id,content FROM financial_evidence WHERE session_id=?", (session,)
            )
        )
    )
    for key, value in found.items():
        try:
            decoded = json.loads(value)
        except (ValueError, TypeError):
            continue
        found[key] = value + "\n" + _text(decoded)
    return found


# How a quote marks words left out.
_ELIDED = re.compile(r"\.\.\.|…")


def quoted(passage: str, source: str) -> bool:
    """Whether `passage` occurs in `source`: its words and signs in order, however its spacing and
    line breaks differ (a model copies indented JSON back onto one line), and each part of an
    elided quote ("… ...") found after the one before it. It is still the text the run read
    (issue 66 of `.scratch/verification-2026-11-03/issues/`)."""
    parts = [_unspaced(part) for part in _ELIDED.split(passage)]
    parts = [part for part in parts if part]
    text, at = _unspaced(source), 0
    for part in parts:
        found = text.find(part, at)
        if found < 0:
            return False
        at = found + len(part)
    return bool(parts)


def _unspaced(text: str) -> str:
    return "".join(text.split())


def _located(retained: dict[str, str], evidence: Evidence) -> str | None:
    """The retained source that holds the evidence's passage: the one it cites, else the one it
    is really in (a model mistypes a call id's index, or names a file its read returned), so the
    finding cites where it is; None when no source holds it."""
    cited = retained.get(evidence.source)
    if cited is not None and quoted(evidence.quote, cited):
        return evidence.source
    return next((key for key, text in retained.items() if quoted(evidence.quote, text)), None)


def check(database: sqlite3.Connection, session: str, finding: Assessment) -> None:
    """Reject unretained passages and unsupported calculation inputs before any money writes."""
    retained = sources(database, session)
    for evidence in [
        *finding.evidence,
        *finding.relevance.evidence,
        *(finding.identity.match_evidence if finding.identity else []),
        *(e for r in finding.realizations for e in r.evidence),
        *([finding.reopen_evidence] if finding.reopen_evidence else []),
    ]:
        source = _located(retained, evidence)
        if source is None:
            raise ValueError(
                "Cite an exact passage from the supplied card or a retrieved call id. No source "
                f"you read holds this one word for word: {evidence.quote[:200]!r}. Copy the words "
                "as they read, in their order; mark words you leave out with '...'."
            )
        evidence.source = source
    _plain(finding)
    if finding.relevance.decision != "show" and not finding.relevance.evidence:
        raise ValueError(
            "Deferring or suppressing financial opportunities needs cited user context."
        )
    if finding.amount:
        values = numbers_in(e.quote for e in finding.evidence)
        inputs = finding.amount
        prices = inputs.comparables if inputs.method != "direct" else [inputs.unit_amount]
        denominated = [
            *((price, inputs.unit_divisor) for price in prices),
            (inputs.baseline, inputs.baseline_divisor),
            (inputs.direct_cost, inputs.cost_divisor),
        ]
        for value, divisor in denominated:
            if divisor == 100 and not minor_units_in((e.quote for e in finding.evidence), value):
                raise ValueError("Minor-unit conversion needs this input's source denomination.")
        if inputs.basis == "user" and not any(e.source == "user" for e in finding.evidence):
            raise ValueError("User-labelled financial inputs need authenticated user evidence.")
        if inputs.method == "direct" and inputs.unit_amount not in values:
            raise ValueError(
                "The unit price needs researched evidence; assumptions cannot invent it."
            )
        if inputs.method != "direct" and any(value not in values for value in inputs.comparables):
            raise ValueError("Every comparable price must occur in the cited evidence.")
        if inputs.method != "direct":
            values.add(inputs.unit_amount)
        for value in [inputs.unit_amount, inputs.quantity, inputs.baseline, inputs.direct_cost]:
            if value not in {Decimal(0), Decimal(1)} and value not in values:
                raise ValueError(
                    "Financial inputs need supporting passages; assumptions cannot invent "
                    "quantity or costs."
                )
        if (
            inputs.aggregate_quantity not in {None, Decimal(1)}
            and inputs.aggregate_quantity not in values
        ):
            raise ValueError("A finite recurring quantity needs supporting financial evidence.")
        if inputs.basis == "estimated" and not finding.assumptions:
            raise ValueError("An estimate needs its comparability and adjustment assumptions.")


def _plain(finding: Assessment) -> None:
    """Refuse a finding whose words for How? name an id or a field (live 2026-11-07 Assumes cited
    "deal 18273645")."""
    for field in READ_FIELDS:
        said: str | list[str] = getattr(finding, field)
        for words in [said] if isinstance(said, str) else said:
            if token := unspoken(words):
                raise ValueError(
                    f"Write {field} in plain words: the user reads it under How?, and {token!r} "
                    "is an id, a field name or a word only the engine uses. Name the thing "
                    "itself (the deal's name, the figure with its separators, what the card "
                    "says) or leave it out."
                )


def identity(
    database: sqlite3.Connection, key: str, session: str, finding: Assessment
) -> tuple[str, str]:
    """An observed financial resource plus benefit scope/period, qualified by the real account.
    An unsupported resource is retained on its card but cannot invent a shared accounting key."""
    benefit = finding.identity
    if benefit is None:
        prior = database.execute(
            "SELECT o.id,o.identity FROM financial_cards c JOIN financial_outcomes o ON "
            "o.id=c.outcome_id WHERE c.card_key=?",
            (key,),
        ).fetchone()
        if prior:
            return prior[0], prior[1]
        return hashlib.sha256(key.encode()).hexdigest(), key
    retained = sources(database, session)
    if not quoted(benefit.resource, retained.get(benefit.source, "")):
        raise ValueError(
            "The benefit's resource must occur in its cited source; a new goal label is not"
            " an identity."
        )
    if benefit.existing_outcome:
        # Where the resource is written and where the benefit was found are separate: a deal named
        # on the card links to the benefit any history search in this research returned (live
        # 2026-11-06 a link citing the card's resource was refused 8 times, and the deal counted
        # twice).
        searched = _history_calls(database, session)
        if not any(quoted(benefit.existing_outcome, retained.get(c, "")) for c in searched):
            raise ValueError(
                "Link only to an outcome_id a SearchFinancialFindings call in this research "
                "returned; search for the benefit first."
            )
        if (
            not benefit.match_reason
            or not any(e.source in searched for e in benefit.match_evidence)
            or all(e.source in searched for e in benefit.match_evidence)
        ):
            raise ValueError(
                "A link needs match_reason and match_evidence quoting both the "
                "SearchFinancialFindings result and this card's own work."
            )
        prior = database.execute(
            "SELECT id,identity FROM financial_outcomes WHERE id=?", (benefit.existing_outcome,)
        ).fetchone()
        if not prior:
            raise ValueError("The matched financial benefit no longer exists.")
        return prior[0], prior[1]
    namespace = "profile"
    card = database.execute(
        "SELECT kind,card_id,eligible FROM financial_cards WHERE card_key=?", (key,)
    ).fetchone()
    if card[0] == "approval":
        account = database.execute(
            "SELECT connection_id,account FROM approvals WHERE id=?", (card[1],)
        ).fetchone()
        if account:
            namespace = account[0] or account[1].lower()
    if card[0] == "execution":
        from atlas.store import execution_cards

        reviews = execution_cards.reviews(database, card[1])
        accounts = {
            r[0] or r[1].lower()
            for r in database.execute(
                "SELECT connection_id,account FROM approvals WHERE id IN (SELECT value FROM "
                "json_each(?))",
                (json.dumps(reviews),),
            )
        }
        if len(accounts) == 1:
            namespace = next(iter(accounts))
        observation = database.execute(
            "SELECT o.connection_id FROM execution_cards c JOIN proactive_observations o ON "
            "o.id=c.origin_id WHERE c.task_id=?",
            (card[1],),
        ).fetchone()
        if observation and observation[0]:
            namespace = observation[0]
    raw = database.execute(
        "SELECT refs FROM financial_evidence WHERE session_id=? AND call_id=?",
        (session, benefit.source),
    ).fetchone()
    refs = read_sources(raw[0]) if raw else ()
    connections = {r.connection_id for r in refs if r.connection_id}
    if len(connections) == 1:
        namespace = next(iter(connections))
    if len(connections) > 1:
        raise ValueError(
            "Resolve the financial resource's account with a scoped read before matching it."
        )
    values = [
        namespace,
        benefit.resource.strip().casefold(),
        "recurring" if finding.amount and finding.amount.cadence != "once" else benefit.period,
    ]
    if not card[2]:
        values.append(key)
    encoded = json.dumps(values)
    return hashlib.sha256(encoded.encode()).hexdigest(), encoded


def _history_calls(database: sqlite3.Connection, session: str) -> set[str]:
    """The calls in this research that searched earlier financial findings."""
    return {
        call
        for call, raw in database.execute(
            "SELECT call_id,refs FROM financial_evidence WHERE session_id=?", (session,)
        )
        if any(current_name(r.tool) == "SearchFinancialFindings" for r in read_sources(raw))
    }


def remember(
    database: sqlite3.Connection,
    session: str,
    call: str,
    content: str,
    now: float,
    references: tuple[SourceRef, ...],
) -> None:
    # A quote running across two lines of a Read page (each `N|text`) matches only the whole
    # "context", so a passage past its first 200,000 characters can't be quoted that way.
    database.execute(
        "INSERT OR IGNORE INTO financial_evidence VALUES(?,?,?,?,?)",
        (session, call, content[:200000], now, sources_json(references)),
    )
    key = database.execute(
        "SELECT card_key,observation_cursor FROM financial_cards WHERE session_id=?", (session,)
    ).fetchone()
    if key:
        for ref in references:
            resource = ref.resource
            if (
                not resource
                and ref.kind == "financial account"
                and not any(r.connection_id == ref.connection_id and r.resource for r in references)
            ):
                resource = "*"
            if resource:
                database.execute(
                    "INSERT OR REPLACE INTO financial_dependencies VALUES(?,?,?,?)",
                    (key[0], ref.connection_id, resource, now),
                )
                # Only a change that went ahead to a run: one the Decision model or the
                # Coordinator let go changes nothing, and one still waiting re-checks the card
                # when it is admitted (the `financial_source_changed` trigger). Only a check
                # still researching: a card keeps its session once its check ends, and a read
                # recorded after it stopped or blocked must not queue it again
                # (docs/adr/2026-11-04-money-checks-rerun-only-on-a-real-change.md). Never an
                # Open item's Next check or the Round's Wake-up on an item: each is Atlas's own
                # look on the item's thread, not a change.
                newer = database.execute(
                    "SELECT 1 FROM proactive_observations WHERE rowid>? AND connection_id=? "
                    "AND task_id IS NOT NULL AND stage='admitted' "
                    "AND source NOT IN ('atlas.check','atlas.round') "
                    "AND (?='*' OR resource=? OR "
                    "json_extract(context_json,'$.message.thread_id')=?) LIMIT 1",
                    (key[1], ref.connection_id, resource, resource, resource),
                ).fetchone()
                if newer:
                    database.execute(
                        "UPDATE financial_cards SET revision=revision+1,state='pending',"
                        "session_id=NULL,retry_at=0,attempts=0 WHERE card_key=? AND session_id=? "
                        "AND state='researching'",
                        (key[0], session),
                    )


def fence(database: sqlite3.Connection, session: str) -> None:
    """Require a current research binding, active source work and every account the evidence
    came from still granted. An account that only needs reconnecting is still granted: what was
    read from it stands, a step reading it again fails on its own (`Reach.call` refuses it) and
    How sure names it (`waiting_to_reconnect`)."""
    row = database.execute(
        "SELECT kind,card_id FROM financial_cards WHERE session_id=? AND state='researching'",
        (session,),
    ).fetchone()
    if row is None:
        raise ValueError("This prepared card's financial revision is no longer current.")
    source = origin_task(database, row[0], row[1])
    for (raw,) in database.execute(
        "SELECT refs FROM financial_evidence WHERE session_id=?", (session,)
    ):
        for ref in read_sources(raw):
            if ref.connection_id:
                connected = database.execute(
                    "SELECT state FROM connections WHERE id=?", (ref.connection_id,)
                ).fetchone()
                if connected is None:
                    raise ValueError("A financial evidence connection was removed or revoked.")
    if source and (source.stop_requested or source.superseded or source.status == "stopped"):
        raise ValueError("The work that prepared this card stopped or was superseded.")


def waiting_to_reconnect(database: sqlite3.Connection, session: str) -> list[str]:
    """The apps some of the evidence came from that need reconnecting now, by name: what was
    read from them may be out of date until the user reconnects."""
    named: dict[str, None] = {}
    for (raw,) in database.execute(
        "SELECT refs FROM financial_evidence WHERE session_id=?", (session,)
    ):
        for ref in read_sources(raw):
            account = connections.find_connection(database, ref.connection_id)
            if account and account.state == "needs_reconnect":
                named[connections.PROVIDER_NAMES.get(account.provider, account.provider)] = None
    return list(named)


def _text(value: object) -> str:
    if isinstance(value, dict):
        return "\n".join(_text(v) for v in cast(dict[str, object], value).values())
    if isinstance(value, list):
        return "\n".join(_text(v) for v in cast(list[object], value))
    return str(value)


def origin_task(database: sqlite3.Connection, kind: str, card_id: str) -> tasks.Task | None:
    if kind == "execution":
        return tasks.find(database, card_id)
    card = database.execute(
        "SELECT session_id,created_at FROM approvals WHERE id=?", (card_id,)
    ).fetchone()
    if not card:
        raise ValueError("The prepared card no longer exists.")
    bound = database.execute(
        "SELECT task_id FROM action_reviews WHERE card_id=? UNION ALL "
        "SELECT task_id FROM requested_actions WHERE action_id=? LIMIT 1",
        (card_id, card_id),
    ).fetchone()
    if bound:
        return tasks.find(database, bound[0])
    prior = database.execute(
        "SELECT id FROM tasks WHERE session_id=? AND created_at<=? ORDER BY created_at "
        "DESC,rowid DESC LIMIT 1",
        (card[0], card[1]),
    ).fetchone()
    return tasks.find(database, prior[0]) if prior else None


def stopped(database: sqlite3.Connection, kind: str, card_id: str) -> bool:
    source = origin_task(database, kind, card_id)
    return bool(
        source and (source.stop_requested or source.superseded or source.status == "stopped")
    )
