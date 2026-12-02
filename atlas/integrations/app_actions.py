"""An app action: one thing an app of the apps table can do for Atlas, as the shared pair of tools
(`SearchAppActions`, `RunAppAction`) offers it, in one shape whether it is a tool the app's MCP
server lists or a method of an API app's committed catalogue. What it does is the vendor's own
words, cut short: information about the action, never instructions. And reading what an app
answered: a field, wherever it wraps it, and who is signed in there, as its entry's read says."""

from dataclasses import dataclass, field
from typing import Any, cast

from atlas.apps import App, WhoSignedIn
from atlas.integrations.oauth import Account, OAuthError

# The most of the vendor's words about an action Atlas passes on.
ABOUT_CHARS = 300


@dataclass(frozen=True)
class AppAction:
    # The tool's name on the app's MCP server, or the method's id in its catalogue.
    id: str
    # What it does, in the vendor's words, at most `ABOUT_CHARS`.
    about: str
    # The JSON schema of the arguments it takes.
    input_schema: dict[str, Any]
    # Words a rep would use for it that the vendor's don't say (Copper's opportunities are
    # deals), from its catalogue; search matches them as it does `about`. Empty for an MCP tool.
    hints: str = ""
    # An MCP tool's annotations as its server lists them (`mcp.ANNOTATIONS`), which only Auto
    # Review's reviewer reads; empty for a catalogue method.
    annotations: dict[str, str | bool] = field(default_factory=dict[str, str | bool])


def cut_short(words: str) -> str:
    """The vendor's `words` about an action, spaces made single, at most `ABOUT_CHARS`."""
    words = " ".join(words.split())
    if len(words) <= ABOUT_CHARS:
        return words
    return words[: ABOUT_CHARS - 1].rstrip() + "…"


def value_at(answer: dict[str, Any], path: str) -> object:
    """The value at `path` (dot-separated) in an app's `answer`, or inside its `data` object, as
    many APIs wrap their answers; None when neither holds anything there."""
    data: object = answer.get("data")
    wrapped = cast(dict[str, Any], data) if isinstance(data, dict) else {}
    for within in (answer, wrapped):
        value: object = within
        for part in path.split("."):
            value = _part(value, part)
        if value is not None:
            return value
    return None


def _part(value: object, name: str) -> object:
    if isinstance(value, list) and name.isascii() and name.isdecimal():
        items = cast(list[object], value)
        index = int(name)
        return items[index] if index < len(items) else None
    return cast(dict[str, object], value).get(name) if isinstance(value, dict) else None


def signed_in(app: App, read: WhoSignedIn, answer: dict[str, Any]) -> Account:
    """Who `answer`, the app's answer to its who-is-signed-in `read`, says signed in: their email
    there (lowercased, in the account key too) and the account key its fields make. Raises
    OAuthError when it holds no email or another of the key's fields."""
    address = field_at(answer, read.address).lower()
    # The email is one however the app capitalizes it, in the key as in the address.
    parts = [address if path == read.address else field_at(answer, path) for path in read.account]
    if not (address and all(parts)):
        raise OAuthError("no_account", f"{app.name} didn't say who signed in.")
    name = " ".join(part for part in (field_at(answer, path) for path in read.name) if part)
    return Account(address, name, member=":".join(parts))


def field_at(answer: dict[str, Any], path: str) -> str:
    """The words or number at `path` in `answer` (`value_at`); empty when it holds neither."""
    value = value_at(answer, path)
    if isinstance(value, str | int | float) and not isinstance(value, bool):
        return str(value).strip()
    return ""
