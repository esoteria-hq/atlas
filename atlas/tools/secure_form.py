"""`RequestUserForm` and `RemapSecureFormFields`: the Secure Form (GLOSSARY: Secure Form), where
the user types a password, code, card detail or other private value that goes straight into a field
on the cloud computer's page; Atlas never sees it.

Before the card shows, the cloud computer checks every target on the live page
(`CloudComputer.private.preflight`); a field it refuses for a structural reason is final for that
page, and the run is told the reason word for word and hands the user the Screen
(`RequestTakeOver`). Otherwise the form is made and the run ends: in a chat the card shows under
the reply, and a background run's form is a card on Approvals (`api/secure_forms.py`). The user's
Submit fills the page in the engine (`approvals.secure_form_fills`) and carries the work on with a
receipt per field; a missed field whose value is still held is pointed at its new target with
`RemapSecureFormFields`, never asked for again (docs/specs/2026-10-29-cloud-computer.md, The Secure
Form). Filling never counts as approval to submit."""

import json
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from atlas.approvals import secure_form_fills
from atlas.approvals.secure_form_fills import NothingHeld
from atlas.integrations.cloud_computer import (
    CloudComputer,
    CloudComputerError,
)
from atlas.integrations.cloud_computer_config import browser_configured
from atlas.integrations.cloud_computer_private_fill import (
    FieldCheck,
    FieldTarget,
    PrivateFillReceipt,
)
from atlas.integrations.cloud_computer_types import Asker
from atlas.secure_form_fields import FormRequest, FormTarget
from atlas.store import secure_forms
from atlas.tools.cloud_computer_asks import STOPPED, Stopped, ask_cloud_computer
from atlas.tools.registry import (
    InARun,
    JsonObject,
    ToolContext,
    invalid_arguments,
    register,
    tool_error,
)
from atlas.tools.sign_in_order import SIGN_IN_ORDER
from atlas.tools.toolsets import REQUEST_USER_FORM
from atlas.tools.untrusted import carries_a_secret

SECURE_FORM_REMAP = "RemapSecureFormFields"

# A field found but not of the kind its value goes in: another target fixes it.
_WRONG_KIND = frozenset({"not_a_password_field", "not_for_secrets"})

_TAKE_OVER = (
    "That is final for this page: don't send the form again. Hand the user the screen with "
    "RequestTakeOver (reason auth), and tell them in one sentence which field it was and "
    "this reason as written."
)


async def request_user_form(args: JsonObject, context: ToolContext) -> str:
    try:
        asked = FormRequest.model_validate(args)
    except ValidationError as error:
        return invalid_arguments(error)
    words = [asked.reason, asked.password_rules, *(field.label for field in asked.fields)]
    if any(carries_a_secret(each) for each in words):
        return tool_error("Keep values out of the form's words: the user types them in the form.")
    targets = [
        FieldTarget(f.id, f.kind, f.target.ref, f.target.selector, f.target.label)
        for f in asked.fields
    ]

    async def check(computer: CloudComputer, asker: Asker) -> tuple[FieldCheck, ...]:
        return await computer.private.preflight(targets, origin=asked.origin, asker=asker)

    try:
        checks = await ask_cloud_computer(context, check)
    except CloudComputerError as error:
        return tool_error(f"{error} The form wasn't shown.")
    except Stopped:
        return tool_error(STOPPED)
    labels = {field.id: field.label for field in asked.fields}
    if misfit := [each for each in checks if each.reason in _WRONG_KIND]:
        named = " ".join(
            f"The {labels.get(each.id, each.id)} field can't take it. {each.detail}"
            for each in misfit
        )
        return tool_error(
            f"The form wasn't shown. {named} Read the page again (ReadPageElements) and give "
            "each field the target its kind goes in."
        )
    if refused := [each for each in checks if each.status == "refused"]:
        # "Password: The field…" would read as a credential to the redaction on the way out.
        named = " ".join(
            f"The {labels.get(each.id, each.id)} field can't be filled. {each.detail}"
            for each in refused
        )
        return tool_error(f"The Secure Form can't fill this page. {named} {_TAKE_OVER}")
    if missing := [labels.get(each.id, each.id) for each in checks if each.status == "missing"]:
        return tool_error(
            f"Atlas couldn't find {', '.join(missing)} on the page, so the form wasn't shown. "
            "Read the page again (ReadPageElements) and give each field a target from it."
        )
    if asked.submit_after_fill and not checks[0].one_line:
        return tool_error(
            "submit_after_fill is for one single-line field, and this field holds more than one "
            "line. Send the form without it and submit with the page's own button."
        )
    form = secure_forms.ask(
        context.database,
        asked,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        task_id=context.task.id if context.task else None,
        now=context.clock().timestamp(),
    )
    return json.dumps(
        {
            "secure_form": form.id,
            # Said to the user as the step's words too; the description says to stop.
            "message": "Asked the user to fill the Secure Form; their answer carries this work on.",
        }
    )


class RemapField(FormTarget):
    id: Annotated[str, Field(min_length=1, max_length=64, description="The field's id.")]


class RemapArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    form_id: Annotated[
        str, Field(min_length=1, max_length=64, description="The form's id, from its receipt.")
    ]
    fields: Annotated[
        list[RemapField],
        Field(
            min_length=1,
            max_length=10,
            description="Every held field, by its id, with its target from a fresh snapshot.",
        ),
    ]


async def secure_form_remap(args: JsonObject, context: ToolContext) -> str:
    try:
        asked = RemapArguments.model_validate(args)
    except ValidationError as error:
        return invalid_arguments(error)
    form = secure_forms.find(context.database, asked.form_id)
    if form is None or form.session_id != context.session_id:
        return tool_error("That isn't a Secure Form of this chat: give its form_id as written.")
    targets = {
        each.id: FormTarget(ref=each.ref, selector=each.selector, label=each.label)
        for each in asked.fields
    }
    now = context.clock().timestamp()

    async def remap(computer: CloudComputer, asker: Asker) -> PrivateFillReceipt:
        return await secure_form_fills.remap(form, targets, computer=computer, asker=asker, now=now)

    try:
        receipt = await ask_cloud_computer(context, remap)
    except NothingHeld:
        return tool_error(
            "The form holds no value any more (filled, or the time to point it elsewhere "
            "passed). Carry on from the page, or hand the user the screen with RequestTakeOver; "
            "don't send the same form again."
        )
    except KeyError as error:
        return tool_error(f"The form holds no value for {error.args[0]}: name only held fields.")
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    return json.dumps(
        receipt_for_the_run(form, receipt, secure_form_fills.held_fields(form.id, now)),
        ensure_ascii=False,
    )


def receipt_for_the_run(
    form: secure_forms.SecureForm,
    receipt: PrivateFillReceipt,
    held: list[str],
) -> JsonObject:
    """What the run is told of a fill: each field's status and the service's words, whether
    Enter was pressed, and what to do next. Never a value. A login's saving is told by
    `approvals.secure_form_saves`."""
    fields: list[JsonObject] = [
        {"id": each.id, "status": each.status}
        | ({"reason": each.reason, "detail": each.detail} if each.status != "filled" else {})
        for each in receipt.fields
    ]
    filled = sum(each.status == "filled" for each in receipt.fields)
    result: JsonObject = {
        "secure_form": form.id,
        "fields": fields,
        "submitted": receipt.submitted,
        "message": f"Filled {filled} of {len(fields)} fields of the Secure Form.",
    }
    steps: list[str] = []
    if held:
        steps.append(
            f"The values of {', '.join(held)} are still held: read the page again "
            f"(ReadPageElements) and call {SECURE_FORM_REMAP} with form_id {form.id} and each "
            "field's new target, all in one call, without asking the user again."
        )
    if receipt.submitted:
        steps.append("Enter was pressed after the code: read the page to see where it went.")
    else:
        steps.append(
            "Nothing was submitted, and filling isn't the user's approval to submit: read the "
            "page (ReadPageElements, never a screenshot while a secret may show), then press the "
            "page's own button under the usual rules."
        )
    result["next"] = " ".join(steps)
    return result


_REQUEST = (
    "Show the user the Secure Form: they type a password, one-time code, card number, expiry, "
    "security code or other private value and it goes straight into the page's field; you never "
    "see it, and get back only whether each field was filled. Use it when a page on the cloud "
    "computer needs such a value the user hasn't sent and no Vault login fills it, instead of "
    "asking in chat. Take a fresh snapshot first and give every field a target from the CURRENT "
    "page (ref, CSS selector or visible label); fields in frames and shadow roots count. origin is "
    "the address bar's. Card number, expiry and security code are separate fields. The page is "
    "checked before the card shows: a refusal is final for that page, so hand over with "
    "RequestTakeOver and quote its reason as written. The card itself tells the user that what "
    "they type goes straight into the page, so add nothing about it. submit_after_fill only for a "
    "one-time code alone. A code the sign-in emailed comes from EnterSignInCode first when Gmail "
    "or Outlook is connected; when the code went to a text message or an authenticator app, when "
    "no mailbox has it after looking again, or when the user would rather type it, send a "
    "one-field form for it with submit_after_fill rather than asking in chat. Returns the form's "
    "id, and this call ends the run: the user's Submit, Dismiss (a no: don't ask again now) or "
    "doing it on the screen carries the work on. Filling never submits: then read the page and "
    "press its own button under the usual rules. Never take a screenshot to check a secret field. "
    "For a sign-in, or a sign-up where the user picks the password, set login with a username "
    "field and a password field: the card saves the login to the user's Vault unless they pick Use "
    "once, and the receipt says which, so don't offer to save it again. When the page shows "
    "password rules, copy them word for word into password_rules. " + SIGN_IN_ORDER
)

_REMAP = (
    "Point Secure Form fields the fill missed at their new targets, when the receipt says their "
    "values are still held: one call with every held field's id and its target from a fresh "
    "snapshot. The user isn't asked again and you never see the values. Not for a form the "
    "receipt says holds nothing any more: don't send the same form again. Returns each field's "
    "fill status, whether Enter was pressed and what to do next."
)

register(
    REQUEST_USER_FORM,
    {"description": _REQUEST, "parameters": FormRequest.model_json_schema()},
    request_user_form,
    check_fn=browser_configured,
    ends_run=True,
    device="cloud computer",
    namespace="atlas",
    step=("ask", "you to fill in a Secure Form"),
    status="signing_in",
    # A Secure Form: Submit, Dismiss or doing it on the screen answers it.
    waits_on="answer",
    in_a_run=InARun(honest_waiting=True),
)
register(
    SECURE_FORM_REMAP,
    {"description": _REMAP, "parameters": RemapArguments.model_json_schema()},
    secure_form_remap,
    check_fn=browser_configured,
    device="cloud computer",
    namespace="atlas",
    step=("fill", "in what you typed in the Secure Form"),
    status="signing_in",
    in_a_run=InARun(progress=True),
)
