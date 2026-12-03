"""Filling a Secure Form (GLOSSARY: Secure Form) with what the user typed, held in the engine's
memory only, as `PrivateValue`s that no text, JSON or pickled form shows.

The values go to the cloud computer's private fill (`CloudComputer.private.fill`) and only a
receipt per field comes back. A field the fill missed for a reason a new target can fix (not found,
not a field, not the kind of field the value goes in, or the field didn't take the value) keeps its
value held for `REMAP_WINDOW` seconds, so the run can point it at the field's new target (`remap`)
without asking the user again; a field refused for a structural reason (a closed shadow root,
another site's frame) is final and holds nothing. Every other value is dropped once the fill
answers, and a held one when it lands, when the window passes or when the work ends (`drop`,
`drop_ended`) (docs/specs/2026-10-29-cloud-computer.md, The Secure Form). Each value goes with its
field's kind, so the cloud computer types a password only into a password field, a remap's too.
Filling never submits, except Enter after a one-field one-time code the run asked to submit; it is
never the user's approval of a submit.
"""

import asyncio
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass

from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_private_fill import (
    FieldReceipt,
    PrivateFieldFill,
    PrivateFillReceipt,
    PrivateValue,
)
from atlas.integrations.cloud_computer_types import Asker
from atlas.secure_form_fields import FieldKind, FormTarget
from atlas.store import tasks
from atlas.store.secure_forms import FieldOutcome, SecureForm

# How long a missed field's value stays held for a remap, in seconds.
REMAP_WINDOW = 300.0

# The misses a new target can fix (a field not found, or not one the value fits, or a page that
# left the site mid-fill); any other refusal is final for the page.
_REMAPPABLE = frozenset(
    {None, "not_a_field", "not_a_password_field", "not_for_secrets", "not_taken", "left_site"}
)


class NothingHeld(Exception):
    """No value of the form is held any more: filled, dropped, or past the window."""


@dataclass
class _Held:
    task_id: str | None
    values: dict[str, PrivateValue]
    until: float


_HELD: dict[str, _Held] = {}
# The timers that drop each form's held values when its window passes.
_TIMERS: dict[str, asyncio.TimerHandle] = {}


async def fill(
    form: SecureForm,
    values: Mapping[str, PrivateValue],
    *,
    computer: CloudComputer,
    asker: Asker,
    now: float,
) -> PrivateFillReceipt:
    """Type `values` (one per field of `form`) into their targets on the page in front, which
    must be on the form's origin; the values of fields missed for a fixable reason stay held for
    `remap`. Raises CloudComputerError (a NoAnswer when they may have been typed) with nothing
    held."""
    targets = {field.id: field.target for field in form.fields}
    return await _filled(
        form, values, targets, computer=computer, asker=asker, now=now, until=now + REMAP_WINDOW
    )


async def remap(
    form: SecureForm,
    targets: Mapping[str, FormTarget],
    *,
    computer: CloudComputer,
    asker: Asker,
    now: float,
) -> PrivateFillReceipt:
    """Type the held values of the fields `targets` names into those new targets. NothingHeld
    when the form holds none of them any more; KeyError naming a field it doesn't hold."""
    held = _HELD.get(form.id)
    if held is None or held.until <= now:
        drop(form.id)
        raise NothingHeld(form.id)
    missing = [field_id for field_id in targets if field_id not in held.values]
    if missing:
        raise KeyError(", ".join(missing))
    values = {field_id: held.values.pop(field_id) for field_id in targets}
    if not held.values:
        drop(form.id)
    # Missed again, a value is held until the first window ends, never a fresh one.
    return await _filled(
        form, values, targets, computer=computer, asker=asker, now=now, until=held.until
    )


def held_fields(form_id: str, now: float) -> list[str]:
    """The ids of the form's fields whose values are still held for a remap."""
    held = _HELD.get(form_id)
    return list(held.values) if held and held.until > now else []


def drop(form_id: str) -> None:
    """Forget every value the form still holds."""
    _HELD.pop(form_id, None)
    timer = _TIMERS.pop(form_id, None)
    if timer is not None:
        timer.cancel()


def drop_ended(database: sqlite3.Connection) -> None:
    """Forget every value held for work that ended (completed, stopped, failed or deleted), so a
    background task's values go with it rather than when the window passes. The engine's upkeep
    calls it each pass (`api.own_work`)."""
    for form_id, held in list(_HELD.items()):
        if held.task_id is None:
            continue
        task = tasks.find(database, held.task_id)
        if task is None or tasks.terminal(task):
            drop(form_id)


def outcomes(receipt: PrivateFillReceipt) -> tuple[FieldOutcome, ...]:
    """The receipt as the form keeps it: each field's status and the service's words."""
    return tuple(FieldOutcome(each.id, each.status, each.detail) for each in receipt.fields)


async def _filled(
    form: SecureForm,
    values: Mapping[str, PrivateValue],
    targets: Mapping[str, FormTarget],
    *,
    computer: CloudComputer,
    asker: Asker,
    now: float,
    until: float,
) -> PrivateFillReceipt:
    kinds: dict[str, FieldKind] = {field.id: field.kind for field in form.fields}
    fields = [
        PrivateFieldFill(
            id=field_id,
            value=values[field_id],
            kind=kinds[field_id],
            ref=target.ref,
            selector=target.selector,
            label=target.label,
        )
        for field_id, target in targets.items()
    ]
    receipt = await computer.private.fill(
        fields,
        origin=form.origin,
        asker=asker,
        # Only a one-time code alone presses Enter itself, a remap's too.
        submit_after_fill=form.submit_after_fill and [each.kind for each in fields] == ["otp"],
    )
    missed = {each.id: values[each.id] for each in receipt.fields if _remappable(each)}
    if missed:
        _hold(form, missed, now, until)
    return receipt


def _remappable(field: FieldReceipt) -> bool:
    return field.status != "filled" and field.reason in _REMAPPABLE


def _hold(form: SecureForm, values: dict[str, PrivateValue], now: float, until: float) -> None:
    if until <= now:
        return
    held = _HELD.get(form.id)
    if held is not None:
        held.values.update(values)
        return
    _HELD[form.id] = _Held(form.task_id, dict(values), until)
    # real clock: drops held secrets from memory once the window ends; a remap checks `now`
    _TIMERS[form.id] = asyncio.get_running_loop().call_later(until - now, drop, form.id)
