"""Cloud-computer HTTP answers distinguish refusals from uncertain dispatched actions."""

from typing import Any, cast

import httpx

from atlas.browser_state import FILLED_FIELDS
from atlas.home_paths import as_shown
from atlas.integrations.cloud_computer_wire import routes_where

_REFUSED = (
    "Atlas's cloud computer refused the key Atlas has for it, so it can't be used until that's"
    " fixed on Atlas's server. Tell the user that's on Atlas's side, and do what you can without"
    " it."
)
# What the model is told when no answer comes back.
NOT_ANSWERING = (
    "Atlas's cloud computer isn't answering right now. Try again in a minute; if it still "
    "doesn't, do what you can without it."
)
SLOW = "Atlas's cloud computer took too long to answer. Try again in a minute."


class CloudComputerError(Exception):
    """The cloud computer couldn't do it; the message says why, in words for the model."""


class Unreachable(CloudComputerError):
    """The connection failed before this request could be dispatched."""


class Asleep(Unreachable):
    """The machine the broker wakes is off, and a call that never wakes it waits for its wake."""


def asleep(response: httpx.Response) -> bool:
    """Whether `response` is the machine's front door saying it sleeps, not the machine."""
    return response.status_code == 503 and response.headers.get("Atlas-Machine-State") == "sleeping"


class BrowserSurface(CloudComputerError):
    """The service refused native observation of Chrome before releasing any pixels."""


class FilledFields(CloudComputerError):
    """The page holds a filled password or payment field Atlas didn't type (the service's
    `FilledFieldsRefusal`): final, as the model is told (`FILLED_FIELDS`); `for_the_user` is the
    service's own words, for a Hand back the user makes."""

    def __init__(self, for_the_user: str) -> None:
        super().__init__(FILLED_FIELDS)
        self.for_the_user = for_the_user


class NameTaken(CloudComputerError):
    """An upload refused because a file already has its path (the service's
    `NameTakenRefusal`)."""


class OlderRelease(CloudComputerError):
    """The cloud computer has no such route: it still runs the release before the one that added
    it, until it next sleeps and wakes on the new one."""


class StopRefused(CloudComputerError):
    """The cloud computer answered a Stop with a refusal no retry changes: a 4xx but 408 and 429
    (a malformed request, a key it doesn't take)."""

    def __init__(self, status: int) -> None:
        super().__init__(f"Atlas's cloud computer refused the Stop (HTTP {status}).")
        self.status = status


def stop_answered(response: httpx.Response) -> None:
    """A Stop's answer: StopRefused for a refusal no retry changes, else as `answered`."""
    if 400 <= response.status_code < 500 and response.status_code not in (408, 429):
        raise StopRefused(response.status_code)
    answered(response, response_object(response))


class NoAnswer(CloudComputerError):
    """The request reached the cloud computer, or may have, but no answer came back: what it
    asked for may have been done."""


# The requests that act on a page, any of which may have sent a sign-in its email (the service's
# `acts_on_page`).
ACTS_ON_PAGE = routes_where("acts_on_page")
# The requests whose server failure may conceal an effect (`may_have_acted`).
MAY_HAVE_ACTED = routes_where("may_have_acted")
# The requests whose 409 still puts the task on the Screen: a protected page belongs there for
# private Take over (`screen_on_refusal`).
SCREEN_ON_REFUSAL = routes_where("screen_on_refusal")


def answered(response: httpx.Response, answer: dict[str, Any]) -> dict[str, Any]:
    if response.status_code == 401:
        raise CloudComputerError(_REFUSED)
    if response.is_success:
        return answer
    error = answer.get("error")
    if isinstance(error, str):
        if response.status_code == 400 and answer.get("surface") == "browser":
            raise BrowserSurface(error)
        if answer.get("fields") == "filled":
            raise FilledFields(error)
        if answer.get("name") == "taken" or _taken_unmarked(response, error):
            raise NameTaken(error)
        raise CloudComputerError(error)
    raise CloudComputerError(f"Atlas's cloud computer failed (HTTP {response.status_code}).")


_TAKEN_WORDS = " is already there: upload it under another name."


def _taken_unmarked(response: httpx.Response, error: str) -> bool:
    """A taken upload path as a cloud computer older than `NameTakenRefusal` refuses it, in
    these words alone: 0.1.10, the oldest one this engine still serves, is one."""
    return response.status_code == 409 and error.endswith(_TAKEN_WORDS)


def response_object(response: httpx.Response) -> dict[str, Any]:
    """The response's JSON object; empty when its body is not JSON or not an object."""
    try:
        parsed: object = response.json()
    except ValueError:
        return {}
    return cast(dict[str, Any], parsed) if isinstance(parsed, dict) else {}


def action_answer(path: str, response: httpx.Response, answer: dict[str, Any]) -> dict[str, Any]:
    """A server failure after an action may conceal an effect; require reconciliation."""
    if response.status_code >= 500 and path in MAY_HAVE_ACTED:
        raise NoAnswer(
            "The computer did not confirm this action. Check its outcome before continuing."
        )
    if path.startswith(_NAMES_FILES):
        answer = cast(dict[str, Any], _shown(answer))
    return answered(response, answer)


# The routes whose answers name the cloud computer's files: their paths reach the model as `~/…`.
_NAMES_FILES = ("/terminal/", "/files/")


def _shown(value: object) -> object:
    if isinstance(value, str):
        return as_shown(value)
    if isinstance(value, dict):
        return {key: _shown(item) for key, item in cast(dict[str, object], value).items()}
    if isinstance(value, list):
        return [_shown(item) for item in cast(list[object], value)]
    return value
