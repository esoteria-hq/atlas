"""browser.health: where Atlas browses, and why Atlas's Chrome can't start, for the health line
(browsing_place)."""

from typing import TYPE_CHECKING

from atlas.api.computer_updates import browser_place
from atlas.api.contracts.browser_health import BrowserHealthParams, BrowserHealthResult
from atlas.api.contracts.registry_connections import BROWSER_HEALTH
from atlas.api.method_answers import answered_by
from atlas.browsing_place import INSTALL_LINE, chrome_cant_start

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def health(_connection: "RpcConnection", _params: BrowserHealthParams) -> BrowserHealthResult:
    return reported()


def reported() -> BrowserHealthResult:
    """Where Atlas browses, and why Atlas's Chrome can't start
    (`browsing_place.chrome_cant_start`), with the command that fixes it: Atlas's install command
    unless another does."""
    said = chrome_cant_start()
    if said is None:
        return BrowserHealthResult(why=None, fix=None, command=None, browser=browser_place())
    return BrowserHealthResult(
        why=said.why, fix=said.fix, command=said.command or INSTALL_LINE, browser=browser_place()
    )


BROWSER_HEALTH_ANSWERS = (answered_by(BROWSER_HEALTH, health),)
