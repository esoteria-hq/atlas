"""Which apps tell Atlas of a change, as the developer chose them: Gmail, Google Calendar and
Drive, Outlook, OneDrive and SharePoint, Teams, Slack, Linear and GitHub, and the products each app
and the Mac's apps cover. Other built-in apps tell Atlas nothing; Atlas reads them on its rounds,
while it works, or at the time a routine sets. A round never goes over the user's money apps
(`gone_over`), and neither the round nor the work it started reads them unless the user made that
work theirs (`tools.unasked_money`). Custom MCP has no automatic round products or monitoring;
selected tools remain available within each task's existing scope. Connectivity alone never means
notices are set up (source health says so). Also the products a round goes over and keeps a last
look for, and the product a Wake-up's fresh read of each source read."""

from dataclasses import dataclass
from typing import Literal

from atlas.config import FINANCE_SWITCHES
from atlas.store.connections import PROVIDER_NAMES

type Transport = Literal["push", "incremental", "scoped", "device", "none", "unavailable"]


@dataclass(frozen=True)
class Capability:
    provider: str
    transport: Transport
    reason: str
    products: tuple[str, ...] = ()


_INSTANT: dict[str, tuple[str, tuple[str, ...]]] = {
    "google": (
        "Gmail, Calendar and Drive tell Atlas the moment something changes, set up as you "
        "connect. Contacts, Tasks, Forms, Chat and Meet don't tell Atlas of changes.",
        ("Gmail", "Calendar", "Drive"),
    ),
    "microsoft": (
        "Outlook, your calendar, OneDrive and your Teams chats tell Atlas the moment something "
        "changes, set up as you connect; Teams channels too where your company's admin "
        "allowed it. Contacts, To Do and OneNote don't tell Atlas of changes.",
        ("Outlook", "Calendar", "OneDrive", "SharePoint", "Teams"),
    ),
    "slack": (
        "Slack tells Atlas of new messages in your DMs and the channels you're in, set up as "
        "you connect.",
        ("Messages",),
    ),
    "linear": (
        "Linear tells Atlas when an issue you're assigned to, created or follow changes, once "
        "your workspace has installed Atlas's Linear app.",
        ("Issues",),
    ),
    "github": (
        "GitHub tells Atlas the moment CI fails, a review is left or a comment is written on the "
        "pull request of one of Atlas's coding jobs, in the Repositories you pick, once their "
        "owner has installed Atlas's GitHub App.",
        ("Repositories",),
    ),
}
_SILENT = (
    "This app doesn't tell Atlas of changes. Atlas reads it on its rounds through your day, "
    "while it works, or at the time a routine sets."
)
_MONEY = (
    "This app doesn't tell Atlas of changes, and Atlas never reads it on its rounds. Atlas reads "
    "it when you ask, at the time a routine you set up says, or while working on news from your "
    "other apps."
)
# The Mac's apps, by connector, with the product each is.
DEVICE_PRODUCTS = {
    "apple_notes": "Notes",
    "imessage": "iMessage",
    "mac_files": "Files",
    "obsidian": "Obsidian",
}
_DEVICE = tuple(DEVICE_PRODUCTS)


def catalogue() -> list[Capability]:
    result = [
        Capability(provider, "push", *_INSTANT[provider])
        if provider in _INSTANT
        else Capability(
            provider,
            "none",
            (
                "No background monitoring is installed for custom MCP. Enabled tools are used "
                "only within the task's existing scope; routines require accepted connection IDs."
                if provider == "custom_mcp"
                else _MONEY
                if provider in FINANCE_SWITCHES
                else _SILENT
            ),
        )
        for provider in PROVIDER_NAMES
    ]
    result.extend(Capability(provider, "none", _SILENT) for provider in _DEVICE)
    return result


def instant(provider: str) -> bool:
    """Whether the app tells Atlas of a change."""
    return provider in _INSTANT


def products(provider: str) -> tuple[str, ...]:
    """The products of the app that tells Atlas of their changes; () for any other app."""
    return _INSTANT[provider][1] if provider in _INSTANT else ()


# The apps that tell Atlas of each change (`connections.instant_sources`): their news reaches it
# as notices through the Decision model, so a round never goes over them again
# (.scratch/proactivity/spec.md).
TELLS_OF_CHANGES = frozenset({"google", "microsoft", "slack", "linear", "github"})


def gone_over(provider: str) -> bool:
    """Whether a round goes over the app: one that can't tell Atlas of its changes, but never one
    of the user's money apps (`config.FINANCE_SWITCHES`)
    (docs/adr/2026-11-18-the-round-never-reads-money-apps.md)."""
    return provider not in TELLS_OF_CHANGES and provider not in FINANCE_SWITCHES


def looked_over(provider: str) -> tuple[str, ...]:
    """The products of the app a round goes over, each with its own last look: the ones that tell
    Atlas of their changes, else the built-in app as a whole. Custom MCP installs no coverage."""
    if provider == "custom_mcp":
        return ()
    return products(provider) or (PROVIDER_NAMES.get(provider, provider),)


# The product a Wake-up's fresh read of each source reads, where it is one product's.
_READ_PRODUCT = {
    "device.file": "Files",
    "device.imessage": "iMessage",
    "device.note": "Notes",
    "device.obsidian": "Obsidian",
    "google.calendar": "Calendar",
    "google.drive": "Drive",
    "graph.calendar": "Calendar",
    "graph.drive": "OneDrive",
    "graph.mail": "Outlook",
    "graph.teams": "Teams",
    "graph.transcripts": "Teams",
    "linear.issue": "Issues",
    "slack.thread": "Messages",
}
_MAIL = {"google": "Gmail", "microsoft": "Outlook"}


def read_product(source: str, provider: str | None) -> str | None:
    """The product a fresh read of `source` read, of a connection of `provider` (None for the
    Mac's apps); None when it read no one product, such as a connection's first assessment or
    Atlas's own records."""
    if provider is None:
        product = _READ_PRODUCT.get(source) if source.startswith("device.") else None
        return product if product in DEVICE_PRODUCTS.values() else None
    if source == "mail.changed":
        product = _MAIL.get(provider, PROVIDER_NAMES.get(provider))
    elif source == "business.changed":
        product = PROVIDER_NAMES.get(provider)
    else:
        product = _READ_PRODUCT.get(source)
    return product if product in looked_over(provider) else None
