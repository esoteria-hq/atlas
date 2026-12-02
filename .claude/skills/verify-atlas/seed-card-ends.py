"""Three cards of Atlas's own work, each with a draft to Olivia: one its work set a moment for
(two hours on), one whose Open item has a deadline (90 minutes on), one with neither (V62's
drive, features/approvals.md). Run with the run's ATLAS_HOME; prints the three drafts' ids."""

import json
from contextlib import closing
from datetime import UTC, datetime, timedelta

from atlas.store import card_moments
from atlas.store.db import connect
from tests.api.card_drafts import a_card_with_a_draft

now = datetime.now(UTC)
made = {}
own, own_draft, _ = a_card_with_a_draft(now)
deadline_card, deadline_draft, item = a_card_with_a_draft(now + timedelta(seconds=1))
plain, plain_draft, _ = a_card_with_a_draft(now + timedelta(seconds=2))
with closing(connect()) as database:
    card_moments.keep(
        database, own, (now + timedelta(hours=2)).timestamp(), "before the 16:00 slot"
    )
    database.execute(
        "UPDATE open_items SET deadline=? WHERE id=?",
        ((now + timedelta(minutes=90)).timestamp(), item),
    )
    database.commit()
print(json.dumps({"own": own_draft, "deadline": deadline_draft, "plain": plain_draft}))
