"""The areas of the user's business Atlas's work belongs to, as the Work section shows them, and the
tables that place work in one: the starters by area (`work_area_starters.json`, each start's words
proven by the skill-picking eval, `tests/test_work_area_starters.py`) and the area of each business
category an app is of. "Area" alone means a code area in the engine (`registry_<area>.py`), so this
type is `WorkArea`; on the wire the field is `area`. A leaf, so every layer may import it."""

import json
from pathlib import Path
from typing import Literal, NotRequired, TypedDict

type WorkArea = Literal["make", "sales", "marketing", "finance", "operations"]

# An app's business category, as Connectors groups apps by what they are for.
type AppCategory = Literal[
    "communication",
    "sales",
    "marketing",
    "finance",
    "productivity",
    "support",
    "operations",
    "hr",
    "research",
    "data",
    "design",
    "engineering",
    "automation",
]


class Starter(TypedDict):
    """Words that start a kind of work in an area, resting on one skill (by its name)."""

    area: WorkArea
    id: str
    skill: str
    kind: str
    title: str
    say: str
    whole: bool
    ends: NotRequired[list[str]]
    acts: bool
    needs: NotRequired[AppCategory]
    app: NotRequired[str]
    mark: NotRequired[str]
    # The day it came to Atlas (YYYY-MM-DD), so a start new to Atlas is new to every user. The
    # first 50 are dated 2026-11-13, the day the desktop's table they came from was last checked.
    added_at: str


STARTERS: tuple[Starter, ...] = tuple(
    json.loads(Path(__file__).with_name("work_area_starters.json").read_text())["starters"]
)

_SKILL_AREAS: dict[str, WorkArea] = {starter["skill"]: starter["area"] for starter in STARTERS}

# Starter skills that set work up rather than do it, so loading one says nothing of the work's
# area: every chat that makes a routine loads writing-routines (Operations' start), and the
# routine's runs take that chat's area.
_SETS_UP_WORK = frozenset({"writing-routines"})


def area_of_skill(name: str) -> WorkArea | None:
    """The area whose starters rest on the skill named `name`; None for any other skill."""
    return None if name in _SETS_UP_WORK else _SKILL_AREAS.get(name)


# The category of the apps on each shelf of Connectors.
SHELF_CATEGORIES: dict[str, AppCategory] = {
    "mail_and_calendar": "communication",
    "chat": "communication",
    "crm": "sales",
    "find_people": "sales",
    "outreach": "marketing",
    "finance": "finance",
    "docs": "productivity",
    "projects": "productivity",
    "code": "engineering",
    "research": "research",
    "automation": "automation",
}

# An app whose category isn't its shelf's, or that is on no shelf (Messages on the user's Mac),
# by its id.
APP_CATEGORIES: dict[str, AppCategory] = {
    "imessage": "communication",
    "figma": "design",
    "canva": "design",
    "gamma": "design",
    "miro": "design",
    "clay": "sales",
    "theirstack": "sales",
    "storeleads": "sales",
    "coresignal": "sales",
    "linear": "productivity",
    "zoho_desk": "support",
    "twilio": "communication",
    "whatsapp_business": "communication",
    "agentmail": "communication",
}

# The area whose apps are of each category. Communication is no area's: work in mail, calendar
# and chat finds its area by the person it is with.
CATEGORY_AREAS: dict[AppCategory, WorkArea] = {
    "design": "make",
    "sales": "sales",
    "marketing": "marketing",
    "finance": "finance",
    "productivity": "operations",
    "operations": "operations",
    "support": "operations",
    "hr": "operations",
}

# The area of work with a person, by their Rolodex relationship.
RELATIONSHIP_AREAS: dict[str, WorkArea] = {
    "client": "sales",
    "prospect": "sales",
    "vendor": "operations",
}
