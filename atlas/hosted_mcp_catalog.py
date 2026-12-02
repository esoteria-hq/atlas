"""Inspected hosted MCP presets and deployment availability, shared by setup and execution."""

import json
import posixpath
from functools import lru_cache
from typing import Literal, cast
from urllib.parse import parse_qsl, unquote, urlsplit

from pydantic import BaseModel, ConfigDict

from atlas import config, paths
from atlas.web_origins import ascii_host


class NotesListing(BaseModel):
    """A tool of a meeting-notes app listing the meetings the user has notes of, with the
    arguments it is asked with: `{first_day}` and `{last_day}` stand for the days (YYYY-MM-DD, UTC)
    the meetings looked for started on."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tool: str
    arguments: dict[str, str] = {}


class HostedPreset(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    service_id: str
    name: str
    url: str
    auth: Literal["anonymous", "bearer", "oauth"]
    category: str
    about: str
    source: str
    advertised_scopes: tuple[str, ...]
    # On until an admin switches it off (`hosted_mcp: disabled:`), as Granola is
    # (docs/adr/2026-11-09-granola-starts-on.md); any other waits for `hosted_mcp: enabled:`.
    starts_on: bool = False
    # The tools listing the meetings the user has notes of in this app, first choice first,
    # which a write-up of a meeting Atlas didn't record is started from (`api.meeting_notes`);
    # none for other apps. Granola's are both its names: `search_meetings`, which another
    # client's live check found in place of `list_meetings` on 2026-11-05, and `list_meetings`, as
    # Granola's own MCP page still names it (docs/adr/2026-11-09-granola-starts-on.md).
    meeting_notes: tuple[NotesListing, ...] = ()

    @property
    def guide(self) -> str:
        return "using-hosted-mcp-" + self.category

    @property
    def connector(self) -> str:
        """What its guide's `connector` names: one per category, as its guide is."""
        return "hosted_mcp_" + self.category

    @property
    def reference(self) -> str:
        return "references/" + self.id + ".md"


@lru_cache(maxsize=1)
def presets() -> tuple[HostedPreset, ...]:
    """Shipped metadata only; this never contacts a provider or grants access."""
    rows = json.loads(paths.hosted_mcp_catalog_file().read_text())
    return tuple(HostedPreset.model_validate(row) for row in rows)


def enabled(preset: HostedPreset) -> bool:
    """The deployment switch: a preset that starts on is on unless `hosted_mcp: disabled:` lists
    it; any other only when `hosted_mcp: enabled:` lists it (`disabled:` naming it changes
    nothing)."""
    settings = config.setting("hosted_mcp")
    choices = cast(dict[str, object], settings) if isinstance(settings, dict) else {}

    def listed(switch: str) -> bool:
        ids = choices.get(switch)
        return isinstance(ids, list) and preset.id in ids

    if preset.starts_on:
        return not listed("disabled")
    return listed("enabled")


def problem(preset: HostedPreset) -> str | None:
    return (
        None
        if enabled(preset)
        else f"{preset.name} is switched off. It isn't available to connect yet."
    )


def _address(url: str) -> tuple[str, str]:
    parts = urlsplit(url)
    host = ascii_host(parts.hostname or "").rstrip(".").casefold()
    path = posixpath.normpath(unquote(parts.path or "/")).rstrip("/")
    return host, path


def at(url: str) -> HostedPreset | None:
    """Bind known paths even with equivalent spelling or additional query parameters."""
    address = _address(url)
    query = set(parse_qsl(urlsplit(url).query))
    matches = [
        preset
        for preset in presets()
        if _address(preset.url) == address and set(parse_qsl(urlsplit(preset.url).query)) <= query
    ]
    return max(matches, key=lambda p: len(urlsplit(p.url).query), default=None)


def require_url(url: str, preset_id: str | None = None) -> HostedPreset | None:
    """Fail closed for removed/off presets and alternative paths on a catalog host."""
    found = at(url)
    if preset_id is not None and (found is None or found.id != preset_id):
        raise ValueError("This hosted connector changed. Reconnect it from its catalog entry.")
    if found is None:
        if any(_address(p.url)[0] == _address(url)[0] for p in presets()):
            raise ValueError("Use this service's catalog endpoint in Connectors.")
        return None
    if refused := problem(found):
        raise ValueError(refused)
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.port not in {None, 443}:
        raise ValueError("Use this service's HTTPS catalog endpoint.")
    return found
