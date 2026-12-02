"""The fence on the user's money apps in work nobody asked for: a call that reaches one is refused
in the hourly Round's work, before the app hears of it. A call reaches a money app when its tool
declares it works through a finance account (`Account("finance")`: a read, a change or a
purchase, and any such tool added later, whatever its handler does), or when `OpenUrl` opens a
money app's site in the cloud computer's browser (`app_sites`). Whether work is the Round's is
kept on the work as it is admitted (`round_started.by_the_round`): the Round, the tidy-up, the
settle and the one-time items cleanup, their Subagents, and the work they started that the user
hasn't made theirs (a Wake-up started for an Open item that isn't the user's, a Next check's
Wake-up on an item such work first wrote, a routine such work set up, work carrying on such a
card, the research on what such a card is worth). Every other call reaches money apps as before:
the user's own work, a card they decided, a routine they saved, edited or ran, work they answered,
wrote into or pressed Try again on, an item they pressed Try again, Resume or Bring back on, and
Atlas's own work outside the Round (a Wake-up an app's change woke, its Next checks and the
routines either set up, which count as the user's ask)
(docs/adr/2026-11-18-the-round-never-reads-money-apps.md).
Grok Bot's proactive check starts a researcher that reads mail, calendar, chat, documents and
code and no money app, and a routine it makes "must fire on an event (…), never on a schedule"
(atlas-studies grokbot updates-2026-11-16/initiative/research/README.md:11-12 and :294-296)."""

from atlas import app_sites
from atlas.config import FINANCE_SWITCHES
from atlas.store import round_started
from atlas.tools.arguments import text
from atlas.tools.declarations import Account, needs_of
from atlas.tools.tool_context import JsonObject, ToolContext

REFUSED = (
    "Not run: work the hourly round started never reaches the user's money apps. Atlas reaches"
    " them when the user asks, or in a routine the user set up. Nothing was read, changed or"
    " bought."
)
# The browser's one call that names the page it goes to.
_OPENS_A_PAGE = "OpenUrl"


def refusal(name: str, arguments: JsonObject, context: ToolContext) -> str | None:
    """Why the call of `name` with `arguments` can't run: it reaches a money app in the Round's
    work. None for any other call, and for one carrying out a card the user decided."""
    if not reaches_money(name, arguments) or context.run.decided_card or context.task is None:
        return None
    return REFUSED if round_started.by_the_round(context.database, context.task) else None


def reaches_money(name: str, arguments: JsonObject) -> bool:
    """Whether the call works through one of the user's finance accounts, or opens a money app's
    site in the cloud computer's browser."""
    needs = needs_of(name)
    if isinstance(needs, Account) and needs.kind == "finance":
        return True
    return name == _OPENS_A_PAGE and app_sites.app_of(text(arguments, "url")) in FINANCE_SWITCHES
