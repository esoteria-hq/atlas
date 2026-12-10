"""browser.health: where Atlas browses, and why Atlas's Chrome can't start, for the health line
(browsing_place)."""

from typing import TYPE_CHECKING

from atlas.api.contracts.browser_health import BrowserHealthParams, BrowserHealthResult
from atlas.api.method_answers import rpc
from atlas.browsing_place import INSTALL_LINE, chrome_cant_start, where_atlas_browses

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def health(_connection: "RpcConnection", _params: BrowserHealthParams) -> BrowserHealthResult:
    return reported()


def reported() -> BrowserHealthResult:
    said = chrome_cant_start()
    browser = where_atlas_browses()
    if said is None:
        return BrowserHealthResult(why=None, fix=None, command=None, browser=browser)
    return BrowserHealthResult(
        why=said.why, fix=said.fix, command=said.command or INSTALL_LINE, browser=browser
    )


BROWSER_HEALTH_ANSWERS = (
    rpc(
        "browser.health",
        health,
        (
            "Why a Self-hosted Atlas can't browse on this computer: its own Chrome couldn't"
            " start at install, or refused a page because Chrome couldn't start, with what"
            " fixes it; null while nothing says so, once it opens a page again or its install"
            " sets it up again, and wherever a cloud computer browses."
        ),
    ),
)
