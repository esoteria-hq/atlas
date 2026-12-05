"""Connecting with a key the rep pastes (Instantly, Clay, and the apps of the apps table connected
with a key, `api_keys`): whose account a key is, Atlas's guesses at the connection's settings from
what the account shows, what the rep should know of a setting the provider couldn't confirm, and a
key the provider refused, in words for the rep. The key itself is kept as the connection's secret
(`tokens.save_key`)."""

from dataclasses import dataclass, field

from atlas.crm_account import CrmAccount
from atlas.workspace import Workspace


@dataclass(frozen=True)
class Guess:
    """An answer Atlas could guess for one of the connection's settings, and why, in the rep's
    words; the key drawer pre-fills it."""

    value: str
    because: str


@dataclass(frozen=True)
class KeyAccount:
    """Whose account a key is: what tells it from the provider's others (Instantly's workspace
    id; Clay's workspace and user), the name it goes by, its address where the provider gives one
    (else empty), Atlas's guesses at the connection's settings, by setting id, and what the rep
    should know of a setting given with the key that the provider didn't confirm (Clay's research
    function it can't find), which never refuses the key; None when nothing. A key pasted in
    place of a sign-in (Linear's) is the account the sign-in would be: in its workspace or CRM
    account, with the scopes the sign-in asks for, so every tool reaches it alike."""

    key: str
    name: str
    address: str = ""
    guesses: dict[str, Guess] = field(default_factory=dict[str, Guess])
    notice: str | None = None
    workspace: Workspace | None = None
    crm: CrmAccount | None = None
    scopes: tuple[str, ...] = ()


class KeyRefused(Exception):
    """The key didn't pass its test read; `str(error)` says why in the rep's words, such as a
    wrong key or a plan that doesn't let apps connect."""
