"""Secure Forms over the socket (GLOSSARY: Secure Form): `secure_form.list`, `.submit`,
`.dismiss` and `.on_screen`, and the `secure_form.card` event.

Submit carries the user's values on its own request, never in the chat's messages: they become
`PrivateValue`s at once, the cloud computer types them into the page
(`approvals.secure_form_fills`), and the work the form was asked for carries on with a receipt per
field, as the user's answer; a login is saved to the Vault unless the user picked Use once
(`approvals.secure_form_saves`), and the receipt says which. Every secret field's value is masked
from then on in everything Atlas reads or keeps (`credential_values.remember`), so a page showing
it back reads `[REDACTED]` to the model, as Grok Bot blanks a Secure Form's values. Dismiss
carries it on as declined, preserving an uncertain fill's outcome and requiring a fresh page read
before further input.
Before dispatch, a durable claim prevents another Submit after a lost response or engine restart;
an uncertain form keeps Do it on the screen and Dismiss until the user resolves it. The user's
next message in the chat ends a waiting form (`end_waiting`), as it cancels a waiting held card:
the model reads why above that message, and nothing else wakes.
Do it on the screen hands the user the cloud computer, and their Hand back carries it on
(`screen_control.hand_back`). In a chat the answer resumes the chat's run; a background run's form
is a card on Approvals, and the answer is its task's next direction
(.scratch/cloud-computer-grok/spec.md, The Secure Form)."""

from __future__ import annotations

import contextlib
import json
import sqlite3
from collections.abc import Callable, Generator
from typing import TYPE_CHECKING

from atlas.api.contracts.registry_chat import (
    SECURE_FORM_DISMISS,
    SECURE_FORM_LIST,
    SECURE_FORM_ON_SCREEN,
    SECURE_FORM_SUBMIT,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.secure_forms import (
    SecureForm,
    SecureFormField,
    SecureFormListParams,
    SecureFormListResult,
    SecureFormOutcome,
    SecureFormParams,
    SecureFormPayload,
    SecureFormResult,
    SecureFormSubmitParams,
)
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.api.sign_in_answers import carry_on, waiting_on
from atlas.approvals import secure_form_fills, secure_form_saves
from atlas.credential_values import remember
from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError, NoAnswer
from atlas.integrations.cloud_computer_private_fill import PrivateValue
from atlas.integrations.cloud_computer_types import Asker
from atlas.store import screen_hand_overs, secure_forms, task_directions, tasks
from atlas.store.db import transaction
from atlas.store.secure_forms import State
from atlas.tools.secure_form import receipt_for_the_run

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_NO_LONGER = "This Secure Form no longer waits."
_BEING_SUBMITTED = "This Secure Form is already being submitted: its answer is on the way."
_LONGEST = 4096

# The forms whose answer is under way: claimed before anything is typed, and let go once the form
# settled (or the answer failed), so a second Submit (another window, a double click) types
# nothing twice and presses no second Enter. The engine is one process, so memory is enough.
_ANSWERING: set[str] = set()


def view(form: secure_forms.SecureForm) -> SecureForm:
    return SecureForm(
        id=form.id,
        session_id=form.session_id,
        tool_call_id=form.tool_call_id,
        task_id=form.task_id,
        origin=form.origin,
        reason=form.reason,
        fields=[
            SecureFormField(id=each.id, label=each.label, kind=each.kind, secret=each.secret)
            for each in form.fields
        ],
        login=form.login,
        savable=form.state == "waiting"
        and form.submission_started_at is None
        and secure_form_saves.offers_saving(form),
        saved=form.saved,
        password_rules=form.password_rules,
        submit_after_fill=form.submit_after_fill,
        code_only=form.code_only,
        state="uncertain"
        if form.state == "waiting" and form.submission_started_at is not None
        else form.state,
        asked_at=form.asked_at,
        settled_at=form.settled_at,
        receipt=[
            SecureFormOutcome(id=each.id, status=each.status, detail=each.detail)
            for each in form.receipt
        ],
        submitted=form.submitted,
    )


def asked_by(database: sqlite3.Connection) -> Callable[[str, str], SecureForm | None]:
    """The Secure Form a tool call asked for, by session and call id, as live runs publish it."""

    def asked(session_id: str, call_id: str) -> SecureForm | None:
        form = secure_forms.of_call(database, session_id, call_id)
        return view(form) if form else None

    return asked


def of_tasks(database: sqlite3.Connection, task_ids: list[str]) -> list[SecureForm]:
    """The forms the tasks `task_ids` asked for, oldest first, for the Atlas card that owns them."""
    return [view(form) for form in secure_forms.of_tasks(database, task_ids)]


async def list_forms(
    connection: RpcConnection, params: SecureFormListParams
) -> SecureFormListResult:
    forms = secure_forms.of_session(connection.database, params.session_id)
    return SecureFormListResult(forms=[view(form) for form in forms])


async def submit(connection: RpcConnection, params: SecureFormSubmitParams) -> SecureFormResult:
    with _answering(params.form_id):
        return await _submitted(connection, params)


async def _submitted(connection: RpcConnection, params: SecureFormSubmitParams) -> SecureFormResult:
    form, task = _waiting(connection, params.form_id)
    wanted = {field.id for field in form.fields}
    if set(params.values) != wanted:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Fill in every field of the form.")
    values = {
        field_id: PrivateValue(value.get_secret_value())
        for field_id, value in params.values.items()
    }
    if any(not 0 < len(each._value) <= _LONGEST for each in values.values()):  # pyright: ignore[reportPrivateUsage] - the length check needs the value, which never leaves this check
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Fill in every field of the form.")
    for field in form.fields:
        if field.secret:
            remember(params.values[field.id].get_secret_value())
    computer = _computer(connection)
    now = connection.accounts.clock().timestamp()
    asker = Asker(form.session_id, task.trigger, task.id, task.epoch)
    plan = secure_form_saves.planned(form, values, params.saving)
    if not secure_forms.begin_submission(connection.database, form.id, now=now):
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "This Secure Form may already have been filled. Look at the page on the Screen "
            "before continuing; Submit won't type its values again.",
        )
    try:
        receipt = await secure_form_fills.fill(
            form, values, computer=computer, asker=asker, now=now
        )
    except NoAnswer as error:
        _published(connection, form.id)
        raise RpcError(
            RpcErrorCode.UNAVAILABLE,
            f"{error} The page may hold what you typed: look at it on the Screen.",
        ) from error
    except CloudComputerError as error:
        secure_forms.submission_refused(connection.database, form.id)
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    await computer.release(form.session_id)
    kept = secure_form_saves.kept(connection.database, form, plan, now=now)
    if not secure_forms.settle(
        connection.database,
        form.id,
        "filled",
        now,
        receipt=secure_form_fills.outcomes(receipt),
        submitted=receipt.submitted,
        saved=kept.saving if kept else None,
        vault_entry=kept.entry_id if kept else None,
    ):
        secure_form_fills.drop(form.id)
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _NO_LONGER)
    told = receipt_for_the_run(form, receipt, secure_form_fills.held_fields(form.id, now))
    if kept:
        told |= kept.for_the_run()
    settled = _published(connection, form.id)
    _carry_on(connection, settled, task, "Filled in the form.", json.dumps(told), now)
    return SecureFormResult(form=view(settled))


async def dismiss(connection: RpcConnection, params: SecureFormParams) -> SecureFormResult:
    with _answering(params.form_id):
        form, task = _waiting(connection, params.form_id)
        now = connection.accounts.clock().timestamp()
        settled = _settled(connection, form, "declined", now)
        told = (
            f'The user dismissed the Secure Form "{form.reason}": they declined. Don\'t ask for '
            "it again now; carry on with what can be done without it, or say what's left."
        )
        told += _uncertain(form)
        _carry_on(connection, settled, task, "Not now.", told, now)
        return SecureFormResult(form=view(settled))


def end_waiting(connection: RpcConnection, session_id: str) -> str | None:
    """The user wrote again in `session_id`: each form still waiting there ends, published, and
    wakes nothing, as their message is the chat's next turn. What the model reads above that
    message; None when no form waited. A form whose answer is under way is left to it."""
    now = connection.accounts.clock().timestamp()
    notes = [
        _wrote_instead(_published(connection, form.id))
        for form in secure_forms.of_session(connection.database, session_id)
        if form.state == "waiting"
        and form.id not in _ANSWERING
        and secure_forms.settle(connection.database, form.id, "ended", now)
    ]
    return "\n".join(notes) or None


def _wrote_instead(form: secure_forms.SecureForm) -> str:
    return (
        f'[You asked the user to fill the Secure Form "{form.reason}" and they wrote in the chat '
        "instead, so the form is closed. Their message below may say why; decide from what they "
        f"wrote, and ask for the form again only if they still want it done.{_uncertain(form)}]"
    )


def _uncertain(form: secure_forms.SecureForm) -> str:
    """What the model must know of a fill whose outcome is unknown; "" for any other form."""
    if form.submission_started_at is None:
        return ""
    outcome = (
        "The code may already have been submitted."
        if form.submit_after_fill
        else "The page may already hold what the user typed."
    )
    return (
        f" The earlier fill outcome is unknown. {outcome} Read the page freshly before any "
        "further input; don't repeat the fill or submit."
    )


async def on_screen(connection: RpcConnection, params: SecureFormParams) -> SecureFormResult:
    with _answering(params.form_id):
        return await _on_screen(connection, params)


async def _on_screen(connection: RpcConnection, params: SecureFormParams) -> SecureFormResult:
    form, task = _waiting(connection, params.form_id)
    computer = _computer(connection)
    try:
        await computer.take_over(form.session_id, task.id)
    except CloudComputerError as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    screen_hand_overs.taken(connection.database, form.session_id, task.id)
    now = connection.accounts.clock().timestamp()
    settled = _settled(connection, form, "on_screen", now)
    with transaction(connection.database):
        tasks.pause(connection.database, task, "sign-in")
        task_directions.add_authority(
            connection.database,
            tasks.root(connection.database, task).id,
            f'The user chose to do the Secure Form "{form.reason}" on the Screen themselves '
            "instead of typing it into the form. Once they hand back, read the page freshly "
            "before going on.",
            now=now,
        )
    return SecureFormResult(form=view(settled))


@contextlib.contextmanager
def _answering(form_id: str) -> Generator[None]:
    """Claim the form's answer, or refuse: another Submit, Dismiss or Do it on the screen for it is
    under way."""
    if form_id in _ANSWERING:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _BEING_SUBMITTED)
    _ANSWERING.add(form_id)
    try:
        yield
    finally:
        _ANSWERING.discard(form_id)


def _waiting(connection: RpcConnection, form_id: str) -> tuple[secure_forms.SecureForm, tasks.Task]:
    """The waiting form and the work waiting on it; refused when either no longer waits, and the
    form, if it still waited, ends."""
    form = secure_forms.find(connection.database, form_id)
    if form is None or form.state != "waiting":
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _NO_LONGER)
    task = waiting_on(connection.database, form.task_id, form.tool_call_id)
    if task is None:
        _settled(connection, form, "ended", connection.accounts.clock().timestamp())
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _NO_LONGER)
    return form, task


def _settled(
    connection: RpcConnection, form: secure_forms.SecureForm, state: State, now: float
) -> secure_forms.SecureForm:
    if not secure_forms.settle(connection.database, form.id, state, now):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _NO_LONGER)
    return _published(connection, form.id)


def _published(connection: RpcConnection, form_id: str) -> secure_forms.SecureForm:
    form = secure_forms.find(connection.database, form_id)
    assert form is not None
    connection.sessions.open(form.session_id).publish(SecureFormPayload(form=view(form)))
    return form


def _carry_on(
    connection: RpcConnection,
    form: secure_forms.SecureForm,
    task: tasks.Task,
    shown: str,
    told: str,
    now: float,
) -> None:
    """The user's answer carries the work on (`sign_in_answers.carry_on`); the form's held values
    are forgotten once nothing can read them any more."""
    carry_on(
        connection,
        form.session_id,
        task,
        form.tool_call_id,
        shown,
        told,
        now,
        lambda: secure_form_fills.drop(form.id),
    )


def _computer(connection: RpcConnection) -> CloudComputer:
    computer = connection.accounts.cloud_computer
    if computer is None:
        raise RpcError(RpcErrorCode.UNAVAILABLE, "This profile has no cloud computer.")
    return computer


SECURE_FORM_ANSWERS = (
    answered_by(SECURE_FORM_LIST, list_forms),
    answered_by(SECURE_FORM_SUBMIT, submit),
    answered_by(SECURE_FORM_DISMISS, dismiss),
    answered_by(SECURE_FORM_ON_SCREEN, on_screen),
)
