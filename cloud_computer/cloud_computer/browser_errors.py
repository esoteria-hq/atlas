"""Browser refusals shared by guarded browser actions and the service."""

from collections.abc import Sequence
from typing import cast


def refuse_failed_action(result: object) -> None:
    """Keep the browser driver's failure and page hints in the public action refusal."""
    if not isinstance(result, dict):
        return
    failed = cast(dict[str, object], result)
    if failed.get("success") == "false":
        hints = failed.get("short_term_memory")
        reason = f"{failed.get('error')}" + (f"\n{hints}" if hints else "")
        raise BrowserRefusal(f"The browser couldn't do that: {reason}")


class BrowserRefusal(Exception):
    """The browser couldn't do what was asked; the message says why, in words for the model,
    and `status` is the HTTP status the service answers with."""

    status = 502


class PageNotOpened(BrowserRefusal):
    """Chrome couldn't open the page; the message names it and Chrome's reason."""


class ElementGone(BrowserRefusal):
    status = 409


class PageStuck(BrowserRefusal):
    status = 504


class NotAllowed(BrowserRefusal):
    status = 400


class BrowserSurface(NotAllowed):
    """Native observation reached Chrome; use fresh browser evidence without native input."""


class NoSuchFile(BrowserRefusal):
    status = 404


class RepTookOver(BrowserRefusal):
    status = 409


class FilledFields(RepTookOver):
    """The page holds a filled credential or payment field Atlas didn't type: no approval or
    retry lets Atlas on with it, only the user on the Screen (`FilledFieldsRefusal`)."""


class MustPropose(BrowserRefusal):
    status = 403


# browser-use reports a failed navigation as RuntimeError("Navigation failed: net::ERR_…").
NAVIGATION_FAILED = "Navigation failed: "
EXPIRED = (
    "The page Atlas filled is gone (it reloaded, closed, or waited longer than two hours), so "
    "nothing was sent: ask Atlas to fill it in again."
)
TOOK_OVER = (
    "The rep took over while Atlas was acting, so Atlas dropped what it was doing: read the page "
    "again once they hand it back."
)
TOOK_OVER_SENDING = "You took over the cloud computer while Atlas was sending it"


def tab_target(tabs: Sequence[tuple[str, object]], tab: int, *, parked: set[str]) -> str:
    """Validate a model's one-based tab choice without entering a parked approval surface."""
    if not 1 <= tab <= len(tabs):
        raise NotAllowed(f"There is no tab {tab}: {len(tabs)} are open.")
    target_id = tabs[tab - 1][0]
    if target_id in parked:
        raise NotAllowed(f"Tab {tab} is waiting for the user's approval; Atlas leaves it alone.")
    return target_id
