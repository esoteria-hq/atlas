"""The suggestions lever's one adapter to the product (features/suggestions.md): the ground this
checkout's engine builds for each suggestion request a page sent (`atlas.api.page_grounds`), read
from the run's profile by pure reads, the way `page.suggest` reads it before it asks the model.

Reads the requests as JSON on stdin (`[{"method": …, "params": …}]`, as the window sent them) and
prints `{"status": …, "grounds": [...]}`: per `page.suggest` request its typed ground as JSON and
the text the model is given; per `starters.today` read the text the day's starters are written from
(the user and day parts, as of the read). Requests of methods that build no ground are left out;
when none of the page's did, the status says so. A checkout from before the area pages has an empty
adapter that says "not on this code", and the model's input is in the lever's `model_requests`
instead. Run with ATLAS_HOME set to the run's profile."""

import dataclasses
import json
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

from atlas.api import day_starters
from atlas.api.contracts.page_suggestions import SuggestedPage
from atlas.api.page_grounds import ground_of as page_ground_of
from atlas.page_ground import render
from atlas.store import db

GROUNDED = "page.suggest"
STARTERS = "starters.today"


def ground_of(
    database: sqlite3.Connection, method: str, params: dict[str, Any]
) -> dict[str, Any] | None:
    """The ground the engine builds for one request: {"typed": …, "text": …}; None for a method
    that builds none."""
    if method == STARTERS:
        return {"typed": None, "text": day_starters.material(database, datetime.now(UTC))}
    if method != GROUNDED:
        return None
    page = SuggestedPage.model_validate(params["page"])
    ground = page_ground_of(database, page, now=datetime.now(UTC))
    typed = dataclasses.asdict(ground)
    typed["subject"] = {"ground": type(ground.subject).__name__, **typed["subject"]}
    return {"typed": typed, "text": render(ground)}


def main() -> None:
    requests = json.loads(sys.stdin.read() or "[]")
    if not requests:
        print(json.dumps({"status": "no request", "grounds": []}))
        return
    grounds = []
    with closing(db.connect()) as database:
        for request in requests:
            found = ground_of(database, request["method"], request.get("params") or {})
            if found is not None:
                grounds.append({"method": request["method"], **found})
    status = "built" if grounds else "no ground for these requests"
    print(json.dumps({"status": status, "grounds": grounds}, default=str))


if __name__ == "__main__":
    main()
