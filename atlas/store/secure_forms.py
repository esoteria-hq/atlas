"""Secure Forms (GLOSSARY: Secure Form): what a run asked the user to type into its cloud
computer's page, and how each form ended. Each waits until the user fills it (Submit), declines it
(Dismiss), does it on the Screen themselves, or the work it was asked for ends; any of these
settles it once. The values typed never reach this table: the engine holds them in memory only
(`approvals.secure_forms`). A login form that settled filled says whether the user saved it to the
Vault or used it once (`saved`), and which Vault login it went into. A submission's start is kept
before dispatch, so a lost response or engine restart never permits a second fill; only a known
refusal clears that claim. An unsettled claimed form is shown as uncertain on the wire."""

import json
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Literal, cast

from atlas.secure_form_fields import FormField, FormRequest
from atlas.store.db import transaction
from atlas.store.lifecycles import SECURE_FORMS
from atlas.store.lifecycles import SecureFormState as State

type FieldStatus = Literal["filled", "refused", "missing"]
# What the user chose for a login they typed: kept in the Vault, or used for this fill only.
type Saving = Literal["vault", "once"]


@dataclass(frozen=True)
class FieldOutcome:
    """How one field's fill went, in the cloud computer's words; never its value."""

    id: str
    status: FieldStatus
    detail: str = ""


@dataclass(frozen=True)
class SecureForm:
    id: str
    session_id: str
    tool_call_id: str
    task_id: str | None
    origin: str
    reason: str
    fields: tuple[FormField, ...]
    login: bool
    submit_after_fill: bool
    state: State
    asked_at: float
    settled_at: float | None = None
    receipt: tuple[FieldOutcome, ...] = ()
    submitted: bool = False
    # The page's password rules, word for word, shown on the card.
    password_rules: str = ""
    saved: Saving | None = None
    # The Vault login the user's values went into, when saved.
    vault_entry: str | None = None
    submission_started_at: float | None = None

    @property
    def code_only(self) -> bool:
        return all(field.kind == "otp" for field in self.fields)


_COLUMNS = (
    "id,session_id,tool_call_id,task_id,origin,reason,fields,login,submit_after_fill,state,"
    "asked_at,settled_at,receipt,submitted,password_rules,saved,vault_entry,submission_started_at"
)


def ask(
    database: sqlite3.Connection,
    asked: FormRequest,
    *,
    session_id: str,
    tool_call_id: str,
    task_id: str | None,
    now: float,
) -> SecureForm:
    """The form a tool call asked for; asking again in the same call keeps the first."""
    fields = json.dumps([field.model_dump(exclude_none=True) for field in asked.fields])
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO secure_forms(id,session_id,tool_call_id,task_id,origin,reason,"
            "fields,login,submit_after_fill,asked_at,password_rules) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                uuid.uuid4().hex,
                session_id,
                tool_call_id,
                task_id,
                asked.origin,
                asked.reason,
                fields,
                int(asked.login),
                int(asked.submit_after_fill),
                now,
                asked.password_rules,
            ),
        )
    found = of_call(database, session_id, tool_call_id)
    assert found is not None
    return found


def find(database: sqlite3.Connection, form_id: str) -> SecureForm | None:
    row = database.execute(f"SELECT {_COLUMNS} FROM secure_forms WHERE id=?", (form_id,)).fetchone()
    return _form(row) if row else None


def of_call(database: sqlite3.Connection, session_id: str, call_id: str) -> SecureForm | None:
    row = database.execute(
        f"SELECT {_COLUMNS} FROM secure_forms WHERE session_id=? AND tool_call_id=?",
        (session_id, call_id),
    ).fetchone()
    return _form(row) if row else None


def of_session(database: sqlite3.Connection, session_id: str) -> list[SecureForm]:
    """The session's forms, oldest first."""
    return [
        _form(row)
        for row in database.execute(
            f"SELECT {_COLUMNS} FROM secure_forms WHERE session_id=? ORDER BY asked_at,rowid",
            (session_id,),
        )
    ]


def of_tasks(database: sqlite3.Connection, task_ids: list[str]) -> list[SecureForm]:
    """The forms the tasks `task_ids` asked for, oldest first."""
    if not task_ids:
        return []
    marks = ",".join("?" * len(task_ids))
    return [
        _form(row)
        for row in database.execute(
            f"SELECT {_COLUMNS} FROM secure_forms WHERE task_id IN ({marks}) "
            "ORDER BY asked_at,rowid",
            task_ids,
        )
    ]


def settle(
    database: sqlite3.Connection,
    form_id: str,
    state: State,
    now: float,
    *,
    receipt: tuple[FieldOutcome, ...] = (),
    submitted: bool = False,
    saved: Saving | None = None,
    vault_entry: str | None = None,
) -> bool:
    """Settle a waiting form as `state`; False, changing nothing, when it no longer waits."""
    outcome = json.dumps([each.__dict__ for each in receipt]) if receipt else None
    with transaction(database):
        return SECURE_FORMS.move(
            database,
            form_id,
            state,
            sources=("waiting",),
            sets={
                "settled_at": now,
                "receipt": outcome,
                "submitted": int(submitted),
                "saved": saved,
                "vault_entry": vault_entry,
            },
        )


def begin_submission(database: sqlite3.Connection, form_id: str, *, now: float) -> bool:
    """Claim a waiting form durably before dispatch. False when a prior submission may have
    reached the page, including one whose engine stopped before keeping its receipt."""
    with transaction(database):
        return bool(
            database.execute(
                "UPDATE secure_forms SET submission_started_at=? "
                "WHERE id=? AND state='waiting' AND submission_started_at IS NULL",
                (now, form_id),
            ).rowcount
        )


def submission_refused(database: sqlite3.Connection, form_id: str) -> None:
    """Allow a new submission only after the cloud computer confirmed nothing was typed."""
    with transaction(database):
        database.execute(
            "UPDATE secure_forms SET submission_started_at=NULL WHERE id=? AND state='waiting'",
            (form_id,),
        )


def _form(row: tuple[object, ...]) -> SecureForm:
    fields = json.loads(cast(str, row[6]))
    receipt = cast(list[dict[str, str]], json.loads(cast(str, row[12])) if row[12] else [])
    return SecureForm(
        id=cast(str, row[0]),
        session_id=cast(str, row[1]),
        tool_call_id=cast(str, row[2]),
        task_id=cast(str | None, row[3]),
        origin=cast(str, row[4]),
        reason=cast(str, row[5]),
        fields=tuple(FormField.model_validate(each) for each in fields),
        login=bool(row[7]),
        submit_after_fill=bool(row[8]),
        state=cast(State, row[9]),
        asked_at=cast(float, row[10]),
        settled_at=cast(float | None, row[11]),
        receipt=tuple(
            FieldOutcome(each["id"], cast(FieldStatus, each["status"]), each["detail"])
            for each in receipt
        ),
        submitted=bool(row[13]),
        password_rules=cast(str, row[14]),
        saved=cast(Saving | None, row[15]),
        vault_entry=cast(str | None, row[16]),
        submission_started_at=cast(float | None, row[17]),
    )
