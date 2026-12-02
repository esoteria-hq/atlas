"""A saved mailbox sending window narrows dispatch and counts unknown reserved sends too."""

import sqlite3
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from atlas.campaign_types import Campaign


def ready(
    database: sqlite3.Connection, campaign: Campaign, email: str, step: str, now: datetime
) -> None:
    window = campaign.plan.send_window
    if window is None:
        return
    local = now.astimezone(ZoneInfo(window.timezone))
    if (
        local.strftime("%a").lower() not in window.days
        or not window.start <= local.strftime("%H:%M") < window.end
    ):
        raise ValueError("Outside this campaign's saved sending window; schedule the next check.")
    start = datetime.combine(local.date(), time(), tzinfo=local.tzinfo)
    end = start + timedelta(days=1)
    reserved = database.execute(
        "SELECT count(*) FROM campaign_messages WHERE campaign_id=? AND created_at>=? "
        "AND created_at<? AND NOT (email=? AND sequence_step_id=?)",
        (campaign.id, start.timestamp(), end.timestamp(), email.casefold(), step),
    ).fetchone()[0]
    if reserved >= window.daily_limit:
        raise ValueError(
            "The saved daily sending limit is reserved; wait for the next sending day."
        )
