"""Private values on their way into a page on the cloud computer, and the receipt that comes back.

A saved password, a code the user typed into a Secure Form: the engine holds each in memory only,
as a `PrivateValue` (its text shows nothing of it, and it has no JSON, pickled or copied form), and
`private_fill_body` is its one way out: the body of the cloud computer's fill-private request
(`PrivateFillRequest` in `cloud_computer/cloud_computer/contracts_private_fill.py`), which the
service types into the page itself. Each names its kind (the Secure Form's), and the service types
a password only into a password field and no other secret into a search box or a text area. Only a
receipt per field comes back (docs/adr/2026-10-29-sign-ins-are-saved-once-for-every-task.md).
Before a Secure Form is shown, `PrivateFills.preflight` checks the same targets on the live page,
with no values at all.
"""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal, NoReturn, cast

from atlas.integrations.cloud_computer_answers import CloudComputerError, NoAnswer
from atlas.integrations.cloud_computer_types import Asker
from atlas.secure_form_fields import FieldKind


class PrivateValue:
    """One value the model must never see."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def __repr__(self) -> str:
        return "PrivateValue(hidden)"

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        return repr(self)

    def __reduce_ex__(self, protocol: object) -> NoReturn:
        raise TypeError("A private value is never stored or copied.")


@dataclass(frozen=True)
class PrivateFieldFill:
    """`value`, a value of `kind`, for the field named `id` in the receipt, found by a snapshot's
    numbered element (`ref`), a CSS `selector`, or the words of its visible `label`: exactly
    one."""

    id: str
    value: PrivateValue
    kind: FieldKind
    ref: int | None = None
    selector: str | None = None
    label: str | None = None

    def _target(self) -> dict[str, Any]:
        return _named(self.ref, self.selector, self.label)


def _named(ref: int | None, selector: str | None, label: str | None) -> dict[str, Any]:
    named = {"ref": ref, "selector": selector, "label": label}
    return {how: where for how, where in named.items() if where is not None}


@dataclass(frozen=True)
class FieldTarget:
    """The field named `id`, for a value of `kind`, found as a `PrivateFieldFill` is, for a
    preflight: no value."""

    id: str
    kind: FieldKind
    ref: int | None = None
    selector: str | None = None
    label: str | None = None


type FieldStatus = Literal["filled", "refused", "missing"]
type FieldReach = Literal["reachable", "refused", "missing"]


@dataclass(frozen=True)
class FieldCheck:
    """Whether one field can be filled: reachable (`one_line`: an input, not a text area);
    refused, with the service's `reason` and fixed `detail` words as a fill would give them; or
    missing from the page."""

    id: str
    status: FieldReach
    reason: str | None = None
    detail: str = ""
    one_line: bool = False


@dataclass(frozen=True)
class FieldReceipt:
    """How one field went: filled; refused, with the service's `reason` (closed_shadow_root,
    other_site_frame, not_a_field, not_a_password_field, not_for_secrets, one_line, not_taken,
    left_site) and its fixed words in `detail`; or missing from the page."""

    id: str
    status: FieldStatus
    reason: str | None = None
    detail: str = ""


@dataclass(frozen=True)
class PrivateFillReceipt:
    fields: tuple[FieldReceipt, ...]
    submitted: bool = False


def private_fill_body(
    fields: Sequence[PrivateFieldFill], *, origin: str, submit_after_fill: bool
) -> dict[str, Any]:
    """The fill-private request's body: these values, for the page on `origin`."""
    return {
        "origin": origin,
        "fields": [
            {
                "id": each.id,
                "kind": each.kind,
                "target": each._target(),  # pyright: ignore[reportPrivateUsage] - the fill is where a private value's target is meant to be read
                "value": each.value._value,  # pyright: ignore[reportPrivateUsage] - the fill is where a private value is meant to be read
            }
            for each in fields
        ],
        "submit_after_fill": submit_after_fill,
    }


def private_fill_receipt(answer: dict[str, Any]) -> PrivateFillReceipt:
    """The service's receipt; ValueError for an answer of another shape."""
    fields = answer.get("fields")
    if not isinstance(fields, list):
        raise ValueError("The cloud computer answered no receipt for the fill.")
    receipts: list[FieldReceipt] = []
    for item in cast(list[object], fields):
        if not isinstance(item, dict):
            raise ValueError("The cloud computer answered no field receipt for the fill.")
        each = cast(dict[str, Any], item)
        status = each.get("status")
        if status not in ("filled", "refused", "missing"):
            raise ValueError(f"The cloud computer answered a field {status!r}.")
        reason = each.get("reason")
        receipts.append(
            FieldReceipt(
                id=str(each.get("id", "")),
                status=status,
                reason=reason if isinstance(reason, str) else None,
                detail=str(each.get("detail", "")),
            )
        )
    return PrivateFillReceipt(fields=tuple(receipts), submitted=answer.get("submitted") is True)


def preflight_answer(answer: dict[str, Any]) -> tuple[FieldCheck, ...]:
    """The service's preflight per field; ValueError for an answer of another shape."""
    fields = answer.get("fields")
    if not isinstance(fields, list):
        raise ValueError("The cloud computer answered no check of the form's fields.")
    checks: list[FieldCheck] = []
    for each in cast(list[dict[str, Any]], fields):
        status = each.get("status")
        if status not in ("reachable", "refused", "missing"):
            raise ValueError(f"The cloud computer answered a field {status!r}.")
        reason = each.get("reason")
        checks.append(
            FieldCheck(
                id=str(each.get("id", "")),
                status=status,
                reason=reason if isinstance(reason, str) else None,
                detail=str(each.get("detail", "")),
                one_line=each.get("one_line") is True,
            )
        )
    return tuple(checks)


type Post = Callable[[str, Asker, dict[str, Any]], Awaitable[dict[str, Any]]]


class PrivateFills:
    """Private fills through the cloud computer's authenticated transport."""

    def __init__(self, post: Post) -> None:
        self._post = post

    async def fill(
        self,
        fields: Sequence[PrivateFieldFill],
        *,
        origin: str,
        asker: Asker,
        submit_after_fill: bool = False,
    ) -> PrivateFillReceipt:
        """Have the cloud computer type each value into its field on the page in front, which must
        be on `origin`; nothing is clicked, except Enter in a single one-time code's one-line field
        when `submit_after_fill` (refused for any other fill). The values travel in this one request
        body. NoAnswer: no answer came back, so values may be typed (and a code submitted); any
        other CloudComputerError: refused, nothing typed (the page is on another site, say)."""
        body = private_fill_body(fields, origin=origin, submit_after_fill=submit_after_fill)
        answer = await self._post("/browser/fill-private", asker, body)
        try:
            receipt = private_fill_receipt(answer)
            if sorted(each.id for each in receipt.fields) != sorted(each.id for each in fields):
                raise ValueError("The receipt doesn't cover every field exactly once.")
        except ValueError:
            raise NoAnswer(
                "The computer returned no complete receipt for this fill. Check the page "
                "before continuing."
            ) from None
        return receipt

    async def preflight(
        self, targets: Sequence[FieldTarget], *, origin: str, asker: Asker
    ) -> tuple[FieldCheck, ...]:
        """Whether each target can be filled on the page in front, which must be on `origin`
        (CloudComputerError otherwise); nothing is typed."""
        named = [
            {
                "id": each.id,
                "kind": each.kind,
                "target": _named(each.ref, each.selector, each.label),
            }
            for each in targets
        ]
        answer = await self._post(
            "/browser/fill-private/preflight", asker, {"origin": origin, "fields": named}
        )
        try:
            return preflight_answer(answer)
        except ValueError as error:
            raise CloudComputerError(str(error)) from None
