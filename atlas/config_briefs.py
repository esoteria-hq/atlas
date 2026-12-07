"""When Atlas's own briefs come: the morning brief's time and how long before a meeting its brief
is written, read from config.yaml (`atlas.config` describes the file and saves them)."""

from datetime import time
from typing import Literal, cast, get_args

from atlas import paths
from atlas.config_file import load as _load

# How long before a meeting its brief comes. The day before is a first meeting with someone from
# outside the user's company the day before and the rest an hour before: what every profile had
# before the choice, so its default.
type BriefLead = Literal["15_minutes", "30_minutes", "60_minutes", "day_before"]


def brief_morning_time() -> str:
    """The configured local morning delivery time; defaults to 06:00."""
    value = _load(paths.config_file()).get("brief_morning_time", "06:00")
    try:
        parsed = time.fromisoformat(str(value))
        if parsed.tzinfo is None and len(str(value)) == 5:
            return str(value)
    except ValueError:
        pass
    return "06:00"


def brief_pre_lead() -> BriefLead:
    """The configured pre-meeting brief lead; the day before when unset or unknown."""
    value = _load(paths.config_file()).get("brief_pre_lead")
    return cast(BriefLead, value) if value in get_args(BriefLead.__value__) else "day_before"
