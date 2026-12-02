"""Password and sign-in windows Compose never reads: the one list the engine enforces
and the desktop sends its helper (old Atlas packages/core/src/capture_blocklist.ts)."""

from typing import Literal
from urllib.parse import unquote, urlsplit

import idna

type Unseen = Literal["private", "never_look"]

# Matched as a prefix of the app's name, lowercased: "1Password 8" is still 1Password.
BLOCKED_APPS = (
    "1password",
    "keychain access",
    "bitwarden",
    "lastpass",
    "dashlane",
    "keepassxc",
    "keepass",
    "enpass",
    "nordpass",
    "passwords",
    "com.apple.passwords",
    "authy",
    "yubico authenticator",
    "google authenticator",
)

# Hosted vaults reached in a browser, matched on the tab's host or any subdomain of it, so a
# lookalike (not1password.com) or a path never matches.
BLOCKED_HOSTS = (
    "1password.com",
    "1password.eu",
    "1password.ca",
    "bitwarden.com",
    "bitwarden.eu",
    "lastpass.com",
    "dashlane.com",
    "nordpass.com",
    "keepersecurity.com",
    "keepersecurity.eu",
    "pass.proton.me",
    "enpass.io",
    "roboform.com",
    "accounts.google.com",
    "myaccount.google.com",
    "account.microsoft.com",
    "login.microsoftonline.com",
    "login.live.com",
    "account.live.com",
    "appleid.apple.com",
    "account.apple.com",
    "idmsa.apple.com",
    "okta.com",
    "auth0.com",
    "onelogin.com",
    "duosecurity.com",
    "login.salesforce.com",
)


def is_blocked(app: str | None, url: str | None) -> bool:
    """Whether this window's context must never reach the model."""
    if app and app.lower().startswith(BLOCKED_APPS):
        return True
    try:
        # Browsers treat a backslash as an HTTP(S) authority separator and decode host escapes.
        hostname = urlsplit(url.replace("\\", "/")).hostname if url else ""
        # The policy names are ASCII; mapping suffices without rejecting underscore subdomains.
        host = idna.uts46_remap(
            unquote(hostname or "", errors="strict"), std3_rules=False, transitional=False
        ).rstrip(".")
    except ValueError:
        host = ""
    return any(host == blocked or host.endswith(f".{blocked}") for blocked in BLOCKED_HOSTS)


def unseen_reason(app: str | None, url: str | None, unseen: Unseen | None) -> Unseen | None:
    """An explicit refusal wins; older clients still meet the engine's independent blocklist."""
    return unseen or ("never_look" if is_blocked(app, url) else None)
