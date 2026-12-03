"""The productivity fixture's Vault chats, on its pretend cloud computer (features/settings.md,
The Vault's sign-ins): each is matched by the words the user starts it with, and its scripted
model makes the calls a sign-in makes, so the real engine and app show what each fix does.

- `SENT`: the user sends their password in the chat; Atlas opens the sign-in page through a
  computerUse Subagent and types it with FillSentValue, then answers.
- `FORM`: Atlas asks with a Secure Form (a username, a password and a recovery phrase marked
  hidden but of kind plain); once the user submits it in the app, a Subagent opens a page that
  shows the password and the phrase back; once they cancel it, Atlas says it didn't sign in.
- `SIGN_UP`: Atlas asks the Vault for a sign-up password the page allows 7 characters for, then 8.
- `ROUTINE` (a routine's instruction): its run leaves a login card for the sign-in page; the
  card's own sign-in work, once the user presses Continue, lists the Vault and fills the login
  saved for the site.
- `STATEMENTS` (another routine's instruction): its login card's sign-in work, once the user
  presses Continue, opens the sign-in page and asks for the login with a Secure Form on the card;
  told the fill's receipt, it says it signed in. `SCENARIOS` hold the cloud computer's private
  fill and let it go, so the user can press Stop on the card while their Submit fills
  (features/cloud-computer.md, A Secure Form's fill that answers late).
- `WORK_LOGIN`: the chat asks for the login with a Secure Form, and asks again for the work
  login when the user writes `USE_WORK_LOGIN`; a receipt is answered with the form it was for.
- `MOVED` and `REMOVE`: Atlas changes the saved contact `Mom`'s address, which Auto Review
  checks, then removes her, which waits on its card for the user's Remove.

What the real thing does that this doesn't: the live model's choice of these calls, and a real
page (the pretend cloud computer types nothing; `fixture evidence` lists its requests); a held
fill waits for the driver, where a real one takes a second or two."""

import json
from collections.abc import Callable
from typing import Any

from card_tour import say  # beside this file, on the script's path

from tests.api.tool_runs import in_computer_use
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation
from tests.fakes.side_calls import is_side_call, is_title_call

type Json = dict[str, Any]

SIGN_IN = "https://app.acme-widgets.example/login"
WELCOME = "https://app.acme-widgets.example/welcome"
USERNAME = "dana@acme-widgets.example"
# Each sign-in's password differs from the one the driver saves in Settings › Vault, which the
# engine masks everywhere, the user's own message included.
SENT_PASSWORD = "fake-blue-lantern-orchard-7"
# What the driver types into the Secure Form, which the welcome page shows back.
FORM_PASSWORD = "fake-silver-canyon-river-3"
PHRASE = "maple-river-stone-42"
SENT = f"Sign in to app.acme-widgets.example as {USERNAME}, my password is {SENT_PASSWORD}"
# What the chat is matched by: its words before the password, which the model reads blanked once
# FillSentValue typed it.
_SENT_START = f"Sign in to app.acme-widgets.example as {USERNAME}"
FORM = "Sign in to Acme widgets for me"
SIGN_UP = "Sign me up for Acme widgets and pick a password"
ROUTINE = "Download the Acme widgets invoices"
STATEMENTS = "Download the Acme widgets statements"
WORK_LOGIN = "Sign in to Acme widgets so I can read my statements"
USE_WORK_LOGIN = "Use my work login instead"
PERSONAL_FORM = "Sign in to Acme widgets"
WORK_FORM = "Sign in to Acme widgets with your work login"
MOVED = "Mom moved to 1 Elm Street, Springfield: update her address"
REMOVE = "Remove Mom from my Vault"
_SIGN_IN_PAGE = (
    "[4]<input type=email id=email />Email\n"
    "[5]<input type=password id=password />Password\n"
    "[7]<input type=text id=phrase />Recovery phrase\n"
    "[6]<button />Sign in"
)
_ECHO = f"[8]<p />Your password is {FORM_PASSWORD} and your recovery phrase is {PHRASE}."
_OPEN_SIGN_IN = f"Open {SIGN_IN} and report what it shows."
_OPEN_WELCOME = f"Open {WELCOME} and report what it says."


def vault_chats(model: FakeOpenAI, computer: FakeCloudComputer) -> None:
    computer.page(SIGN_IN, title="Sign in to Acme widgets", snapshot=_SIGN_IN_PAGE)
    computer.page(WELCOME, title="Welcome to Acme widgets", snapshot=_ECHO)
    for words, title in (
        (_SENT_START, "Acme sign-in"),
        (FORM, "Acme form"),
        (SIGN_UP, "Acme sign-up"),
    ):
        model.fallback_reply(json.dumps({"title": title}), when=_titling(words))
    _helper(model, _OPEN_SIGN_IN, SIGN_IN, "The Acme widgets sign-in page is open.")
    _helper(model, _OPEN_WELCOME, WELCOME, f"The page says: {_ECHO}")
    _sent(model)
    _form(model)
    _sign_up(model)
    _routine(model)
    _statements(model)
    _work_login(model)
    _contacts(model)


def _statements(model: FakeOpenAI) -> None:
    form = {
        "origin": "https://app.acme-widgets.example",
        "reason": "Sign in to Acme widgets for the statements",
        "login": True,
        "fields": [
            {"id": "username", "label": "Email", "kind": "username", "target": {"ref": 4}},
            {"id": "password", "label": "Password", "kind": "password", "target": {"ref": 5}},
        ],
    }
    model.fallback_reply(
        ToolCall("LeaveLoginCard", {"address": SIGN_IN}, call_id="statements-card"),
        when=_run(STATEMENTS, None, signing_in=False),
    )
    model.fallback_reply(
        "The statements wait for the Acme widgets sign-in.",
        when=_run(STATEMENTS, "statements-card", signing_in=False),
    )
    model.fallback_reply(
        ToolCall("OpenUrl", {"url": SIGN_IN}, call_id="statements-open"),
        when=_run(STATEMENTS, None, signing_in=True),
    )
    model.fallback_reply(
        ToolCall("RequestUserForm", form, call_id="statements-form"),
        when=_run(STATEMENTS, "statements-open", signing_in=True),
    )
    model.fallback_reply(
        "Asked for the Acme widgets login.",
        when=_run(STATEMENTS, "statements-form", signing_in=True),
    )
    # Told the receipt (a message, like the user's Continue): the newest match wins, so after the
    # first call's.
    model.fallback_reply(
        "Signed in to Acme widgets and downloaded the statements.",
        when=lambda body: _run(STATEMENTS, None, signing_in=True)(body) and _receipt(body),
    )


def _work_login(model: FakeOpenAI) -> None:
    """`WORK_LOGIN`: the chat asks for the login with a Secure Form; the user's next message
    (`USE_WORK_LOGIN`) has it ask again for the work login; a receipt is answered by naming the
    form it was for."""

    def form(reason: str) -> Json:
        fields = [
            {"id": "username", "label": "Email", "kind": "username", "target": {"ref": 4}},
            {"id": "password", "label": "Password", "kind": "password", "target": {"ref": 5}},
        ]
        origin = "https://app.acme-widgets.example"
        return {"origin": origin, "reason": reason, "login": True, "fields": fields}

    model.fallback_reply(json.dumps({"title": "Acme logins"}), when=_titling(WORK_LOGIN))
    model.fallback_reply(_delegate(_OPEN_SIGN_IN, "login-open"), when=_chat(WORK_LOGIN, None))
    model.fallback_reply(
        ToolCall("RequestUserForm", form(PERSONAL_FORM), call_id="login-personal"),
        when=_chat(WORK_LOGIN, "login-open"),
    )
    model.fallback_reply(
        ToolCall("RequestUserForm", form(WORK_FORM), call_id="login-work"),
        when=lambda body: _chat(WORK_LOGIN, None)(body) and _said_last(body, USE_WORK_LOGIN),
    )
    for reason, call_id in ((PERSONAL_FORM, "login-personal"), (WORK_FORM, "login-work")):
        model.fallback_reply(
            say(f"Signed in with what you typed in “{reason}”.", end_turn=True),
            when=lambda body, call_id=call_id: (
                _chat(WORK_LOGIN, None)(body) and _receipt_of(body, call_id)
            ),
        )


def _receipt(body: Json) -> bool:
    """Whether the request's last item is a Secure Form's receipt, told as the user's answer."""
    said = conversation(body)
    return bool(said) and '"secure_form"' in str(said[-1].get("content", ""))


def _receipt_of(body: Json, call_id: str) -> bool:
    """Whether the last item is the receipt of the Secure Form the call `call_id` asked for."""
    if not _receipt(body):
        return False
    said = str(conversation(body)[-1]["content"])
    form = json.JSONDecoder().raw_decode(said[said.index("{") :])[0]["secure_form"]
    return any(
        item.get("call_id") == call_id and json.loads(item["output"]).get("secure_form") == form
        for item in conversation(body)
        if item.get("type") == "function_call_output"
    )


def _said_last(body: Json, words: str) -> bool:
    said = conversation(body)
    return bool(said) and words in str(said[-1].get("content", ""))


def _hold_private_fill(computer: FakeCloudComputer) -> dict[str, object]:
    """The cloud computer's next private fill waits until `release-private-fill`."""
    computer.private_fill_hold = Hold()
    return {"held": "the next private fill"}


def _release_private_fill(computer: FakeCloudComputer) -> dict[str, object]:
    """Let the held private fill answer; later fills answer at once."""
    hold = computer.private_fill_hold
    if hold is None:
        raise ValueError("No private fill is held: run fixture hold-private-fill first.")
    computer.private_fill_hold = None
    hold.release()
    return {"released": "the private fill", "it_had_reached_the_hold": hold.reached()}


# `fixture <name>` on the productivity fixture's pretend cloud computer.
SCENARIOS: dict[str, Callable[[FakeCloudComputer], dict[str, object]]] = {
    "hold-private-fill": _hold_private_fill,
    "release-private-fill": _release_private_fill,
}


def _sent(model: FakeOpenAI) -> None:
    fill = {
        "site": "https://app.acme-widgets.example",
        "fields": [
            {"value": USERNAME, "kind": "username", "ref": 4},
            {"value": SENT_PASSWORD, "kind": "password", "ref": 5},
        ],
    }
    model.fallback_reply(_delegate(_OPEN_SIGN_IN, "sent-open"), when=_chat(_SENT_START, None))
    model.fallback_reply(
        ToolCall("FillSentValue", fill, call_id="sent-fill"), when=_chat(_SENT_START, "sent-open")
    )
    model.fallback_reply(
        say("Filled your email and password on Acme widgets.", end_turn=True),
        when=_chat(_SENT_START, "sent-fill"),
    )


def _form(model: FakeOpenAI) -> None:
    form = {
        "origin": "https://app.acme-widgets.example",
        "reason": "Sign in to Acme widgets",
        "login": True,
        "fields": [
            {"id": "username", "label": "Email", "kind": "username", "target": {"ref": 4}},
            {"id": "password", "label": "Password", "kind": "password", "target": {"ref": 5}},
            {
                "id": "phrase",
                "label": "Recovery phrase",
                "kind": "plain",
                "secret": True,
                "target": {"ref": 7},
            },
        ],
    }
    model.fallback_reply(_delegate(_OPEN_SIGN_IN, "form-open"), when=_chat(FORM, None))
    model.fallback_reply(
        ToolCall("RequestUserForm", form, call_id="form-ask"), when=_chat(FORM, "form-open")
    )
    model.fallback_reply(_delegate(_OPEN_WELCOME, "form-welcome"), when=_answered_form(FORM))
    model.fallback_reply(
        say("Signed in to Acme widgets.", end_turn=True), when=_chat(FORM, "form-welcome")
    )
    model.fallback_reply(
        say("I didn't sign in to Acme widgets, since you cancelled the form.", end_turn=True),
        when=_declined_form(FORM),
    )


def _sign_up(model: FakeOpenAI) -> None:
    def login(longest: int) -> Json:
        details = {
            "site": "https://app.acme-widgets.example/sign-up",
            "username": "sam@acme-widgets.example",
            "password_rules": {"max_length": longest},
        }
        return {"kind": "login", "details": details}

    model.fallback_reply(
        ToolCall("SaveVaultEntry", login(7), call_id="up-7"), when=_chat(SIGN_UP, None)
    )
    model.fallback_reply(
        ToolCall("SaveVaultEntry", login(8), call_id="up-8"), when=_chat(SIGN_UP, "up-7")
    )
    model.fallback_reply(
        say("Saved an 8-character password the Vault made for Acme widgets.", end_turn=True),
        when=_chat(SIGN_UP, "up-8"),
    )


def _routine(model: FakeOpenAI) -> None:
    model.fallback_reply(
        ToolCall("LeaveLoginCard", {"address": SIGN_IN}, call_id="routine-card"),
        when=_run(ROUTINE, None, signing_in=False),
    )
    model.fallback_reply(
        "The invoices wait for the Acme widgets sign-in.",
        when=_run(ROUTINE, "routine-card", signing_in=False),
    )
    steps = [
        ("card-open", "OpenUrl", {"url": SIGN_IN}),
        ("card-list", "ListVaultEntries", {}),
        ("card-fill", "FillVaultLogin", _fill_listed),
        ("card-click", "ClickElement", {"ref": 6}),
        ("card-signed-in", "ReportSignedIn", {}),
    ]
    after: str | None = None
    for call_id, name, arguments in steps:
        model.fallback_reply(
            ToolCall(name, arguments, call_id=call_id), when=_run(ROUTINE, after, signing_in=True)
        )
        after = call_id
    model.fallback_reply("Signed in to Acme widgets.", when=_run(ROUTINE, after, signing_in=True))


def _contacts(model: FakeOpenAI) -> None:
    for words, title in ((MOVED, "Mom's address"), (REMOVE, "Remove Mom")):
        model.fallback_reply(json.dumps({"title": title}), when=_titling(words))

    def moved(body: Json) -> Json:
        details = {"addresses": ["1 Elm Street, Springfield"]}
        return {"kind": "contact", "id": _mom(body, "moved-list"), "details": details}

    def removed(body: Json) -> Json:
        return {"kind": "contact", "id": _mom(body, "remove-list")}

    model.fallback_reply(
        ToolCall("ListVaultEntries", {}, call_id="moved-list"), when=_chat(MOVED, None)
    )
    model.fallback_reply(
        ToolCall("EditVaultEntry", moved, call_id="moved-edit"), when=_chat(MOVED, "moved-list")
    )
    model.fallback_reply(
        say("Updated Mom's address in your Vault.", end_turn=True),
        when=_chat(MOVED, "moved-edit"),
    )
    model.fallback_reply(
        ToolCall("ListVaultEntries", {}, call_id="remove-list"), when=_fresh(REMOVE)
    )
    model.fallback_reply(
        ToolCall("DeleteVaultEntry", removed, call_id="remove-mom"),
        when=_chat(REMOVE, "remove-list"),
    )
    model.fallback_reply(
        say("Removing Mom waits on your Allow on its card.", end_turn=True),
        when=_chat(REMOVE, "remove-mom"),
    )
    model.fallback_reply(
        say("Removed Mom from your Vault.", end_turn=True), when=_woken_after(REMOVE, "remove-mom")
    )


def _fresh(words: str) -> Callable[[Json], bool]:
    """The chat started with `words`, on its first call: no tool has answered in it yet."""
    return lambda body: (
        not in_computer_use(body)
        and _holds(body, words)
        and not any(item.get("type") == "function_call_output" for item in conversation(body))
    )


def _woken_after(words: str, call_id: str) -> Callable[[Json], bool]:
    """The chat started with `words`, woken by the user's decision on the card the call `call_id`
    made: that call answered earlier, and the newest item is a message."""
    return lambda body: (
        not in_computer_use(body)
        and _holds(body, words)
        and _last_answer(body) is None
        and any(item.get("call_id") == call_id for item in conversation(body))
    )


def _mom(body: Json, call_id: str) -> str:
    """The id of the contact labelled Mom, as ListVaultEntries listed it."""
    listed = _output(body, call_id)
    return next(entry["id"] for entry in listed["entries"] if entry.get("label") == "Mom")


def _fill_listed(body: Json) -> Json:
    """FillVaultLogin of the login ListVaultEntries listed for the site, by its fill references."""
    listed = _output(body, "card-list")
    username, password = next(
        entry["fill_references"]
        for entry in listed["entries"]
        if entry.get("kind") == "login" and "https://app.acme-widgets.example" in entry["sites"]
    )
    return {"fields": [{"reference": username, "ref": 4}, {"reference": password, "ref": 5}]}


def _delegate(assignment: str, call_id: str) -> ToolCall:
    start = {
        "subagent_type": "computerUse",
        "description": "Open the page",
        "prompt": assignment,
        "run_in_background": False,
    }
    return ToolCall("Task", start, call_id=call_id)


def _helper(model: FakeOpenAI, assignment: str, url: str, report: str) -> None:
    model.fallback_reply(
        ToolCall("OpenUrl", {"url": url}), when=_in_helper(assignment, answered=False)
    )
    model.fallback_reply(f"Status: done. {report}", when=_in_helper(assignment, answered=True))


def _titling(words: str) -> Callable[[Json], bool]:
    return lambda body: is_title_call(body) and words in json.dumps(body, ensure_ascii=False)


def _chat(words: str, after: str | None) -> Callable[[Json], bool]:
    """The chat started with `words`, its last item the answer to the call `after` (None: the
    user's message)."""
    return lambda body: (
        not in_computer_use(body) and _holds(body, words) and _last_answer(body) == after
    )


def _answered_form(words: str) -> Callable[[Json], bool]:
    """The chat started with `words`, carried on by the user's Submit of its Secure Form."""

    def answered(body: Json) -> bool:
        said = conversation(body)
        return (
            not in_computer_use(body)
            and _holds(body, words)
            and bool(said)
            and str(said[-1].get("content", "")).startswith('{"secure_form"')
        )

    return answered


def _declined_form(words: str) -> Callable[[Json], bool]:
    """The chat started with `words`, carried on by the user's Cancel of its Secure Form."""

    def declined(body: Json) -> bool:
        said = conversation(body)
        return (
            not in_computer_use(body)
            and _holds(body, words)
            and bool(said)
            and "dismissed the Secure Form" in str(said[-1].get("content", ""))
        )

    return declined


def _run(words: str, after: str | None, *, signing_in: bool) -> Callable[[Json], bool]:
    """The routine run (or, `signing_in`, its login card's sign-in work) whose words hold
    `words`, its last item the answer to `after`."""

    def matched(body: Json) -> bool:
        tools = {tool.get("name") for tool in body.get("tools", [])}
        return (
            _holds(body, words)
            and ("ReportSignedIn" in tools) == signing_in
            and _last_answer(body) == after
        )

    return matched


def _in_helper(assignment: str, *, answered: bool) -> Callable[[Json], bool]:
    def matched(body: Json) -> bool:
        if not in_computer_use(body) or not _holds(body, assignment):
            return False
        return (_last_answer(body) is not None) == answered

    return matched


def _holds(body: Json, words: str) -> bool:
    return not is_side_call(body) and words in json.dumps(body.get("input"), ensure_ascii=False)


def _last_answer(body: Json) -> str | None:
    """The call id the request's last item answers, or None when it is a message."""
    said = conversation(body)
    if not said or said[-1].get("type") != "function_call_output":
        return None
    return str(said[-1]["call_id"])


def _output(body: Json, call_id: str) -> Json:
    return next(
        json.loads(item["output"])
        for item in conversation(body)
        if item.get("type") == "function_call_output" and item["call_id"] == call_id
    )
