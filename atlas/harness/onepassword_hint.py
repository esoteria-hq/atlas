"""Prompt turn hint injected cleanly when a user explicitly tags `@1Password` in chat."""

from __future__ import annotations

import re
from typing import Literal, Protocol

type OnePasswordHintMode = Literal["brokered_oauth", "local_desktop_relay", "disconnected"]

_MENTION = re.compile(r"(?<!\w)@1password\b", re.IGNORECASE)


class _OnePasswordStatusLike(Protocol):
    """Structural status surface accepted by `onepassword_turn_hint` without layer coupling."""

    @property
    def connected(self) -> bool: ...

    @property
    def mode(self) -> OnePasswordHintMode: ...

    @property
    def account_label(self) -> str | None: ...

    @property
    def active_leases(self) -> int: ...

    @property
    def detected_on_device(self) -> bool: ...

    @property
    def detected_platform(self) -> str | None: ...

    @property
    def pairing_error(self) -> str | None: ...


def mentions_onepassword(text: str) -> bool:
    """Return True when `text` contains a standalone `@1Password` mention."""
    return bool(_MENTION.search(text))


def onepassword_turn_hint(status: _OnePasswordStatusLike) -> str:
    """Build concise, zero-shared-vault broker instructions for a `@1Password` turn."""
    if status.connected:
        account = f" ({status.account_label})" if status.account_label else ""
        lease_note = f" Active 10-minute leases in this session: {status.active_leases}."
        return (
            f"[1Password broker context: Connected via {status.mode}{account}.{lease_note} "
            "Never read local 1Password files or migrate logins into the Atlas Vault. "
            "Load the `cloud-computer` tools via GetDynamicTools if needed, call "
            "GetOnePasswordStatus, then call RequestOnePasswordLogins for 1 to 5 specific "
            "origins/parts (`username`, `password`, `totp`), wait for user approval, and use "
            "FillOnePasswordLogin to fill directly into the browser without seeing values.]"
        )
    detected_note = (
        f"1Password app detected on {status.detected_platform or 'this device'}, currently "
        "not paired."
        if status.detected_on_device
        else "1Password is not currently connected."
    )
    error_note = f" Prior pairing error: {status.pairing_error}" if status.pairing_error else ""
    return (
        f"[1Password broker context: {detected_note}{error_note} "
        "Never read local 1Password files or guess passwords. Load the `cloud-computer` "
        "tools via GetDynamicTools if needed, call GetOnePasswordStatus and "
        "RequestOnePasswordLogins (which returns a structured `not_connected` fallback), "
        "and either invite the user to Connect 1Password or fall back cleanly to "
        "RequestUserForm if they prefer entering credentials directly.]"
    )
