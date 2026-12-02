"""Make a saved routine one of Atlas's own goals, as Atlas made them before routine runs got chat's
tools: its scope still lists the tools it was saved with, which no run reads any more. Or make it
an Open item's check: Atlas's own work, whose runs may ask."""

import json
from contextlib import closing

from atlas.store.db import connect

# The run controls (by their old names) every goal listed when routines were narrowed to tools.
_LISTED_CONTROLS = (
    "routine_schedule",
    "UpdateRoutineProgress",
    "routine_check",
    "AskUserQuestion",
    "ReadRetainedSource",
    "PublishResultCard",
)


def make_atlas_goal(routine_id: str, *tools: str) -> None:
    """`tools` beyond the run controls its saved scope lists."""
    scope = {"allowed_tools": sorted({*_LISTED_CONTROLS, *tools})}
    with closing(connect()) as database:
        database.execute(
            "INSERT INTO routine_automation(routine_id,subject,reason,goal,scope_json,match_key) "
            "VALUES(?,?,?,?,?,?)",
            (
                routine_id,
                "goal:" + routine_id,
                "Atlas follows this goal.",
                "Follow the goal.",
                json.dumps(scope),
                "goal:" + routine_id,
            ),
        )
        database.commit()


def make_open_item_check(routine_id: str, *, check_at: float | None = 1791648000) -> None:
    """The routine is the check of an Open item Atlas keeps. `check_at` is the item's Next check
    (2026-10-10 16:00 UTC by default), which starts a Wake-up on the item once it comes due; None
    leaves the item waiting for news."""
    with closing(connect()) as database:
        database.execute(
            "INSERT INTO open_items(id,goal_key,text,done_when,next,waiting_on,check_at,"
            "created_at,updated_at) VALUES(?,?,'Follow the goal','It is done','Check it','none',"
            "?,1,1)",
            ("item:" + routine_id, "goal:" + routine_id, check_at),
        )
        database.execute(
            "INSERT INTO open_item_checks(item_id,routine_id,item_revision) VALUES(?,?,1)",
            ("item:" + routine_id, routine_id),
        )
        database.commit()
