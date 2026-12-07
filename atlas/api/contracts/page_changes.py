"""pages.changed: which pages' reads changed, sent to every client (a profile event)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

# What each page name covers: `cards` the Atlas cards (execution.list), `documents` the documents
# (document.list), `routines` the routines (routine.list), `upcoming` what runs in the user's next
# days (routine.upcoming), `connections` the connectors and connections (connector.list,
# connection.list), `money` this month's figures (financial.summary, worth.tally), `rolodex` the
# Rolodex's page list (rolodex.pages without words), `calendar` this month's meetings
# (calendar.list for this month or a day in it), `trail` What Atlas did and Home's Results
# (trail.list's newest page, and its unseen Results), `approvals` the approval.list
# cohort whose row words can change when another card changes, `chats` the user's chat list
# (session.list as the desktop reads it: its order, titles and when Atlas last said something), and
# `model` the health line's model problem (model.health), named when it is raised or cleared, and
# `browser` why Atlas's Chrome can't start (browser.health), named when it is said or cleared.
type ChangedPage = Literal[
    "cards",
    "documents",
    "routines",
    "upcoming",
    "connections",
    "money",
    "rolodex",
    "model",
    "browser",
    "calendar",
    "trail",
    "approvals",
    "chats",
]


class PagesChangedPayload(BaseModel):
    """What these pages show changed, whoever changed it: read them again. A client first hears it
    naming every page the engine follows, on connecting; a page named there is one the engine
    tells about, so the client needn't ask again until it is named once more."""

    model_config = ConfigDict(extra="forbid")

    pages: list[ChangedPage]
