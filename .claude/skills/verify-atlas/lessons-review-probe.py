"""Ask a run's Lessons review question again on the live model and print what it answered (its
edits and its offer) and what code would make of the offer, writing nothing
(features/proactivity.md, Lessons offers). `fixture evidence` keeps a side call's usage, not its
words, so this is how a verifier reads which offer the model chose and why code made none.

Usage, from the repo root, on the Mac, with the model's key (DEEPSEEK_API_KEY) exported:

    ATLAS_HOME=.verify/<run>/home uv run python \
        .claude/skills/verify-atlas/lessons-review-probe.py [tries]

Each try is one model call (about a cent). It neither writes LESSONS.md nor makes a card."""

import asyncio
import json
import os
import sys
from contextlib import closing
from datetime import UTC, datetime

from atlas.api import lessons_review as review
from atlas.api import lessons_review_offers as offers
from atlas.config import rep_timezone
from atlas.harness.openai_transport import client_from_config
from atlas.memory import lessons
from atlas.side_model import side_model
from atlas.store import cards_log, db, heartbeat_file, lesson_offer_cards
from atlas.store import lesson_offers as offer_rules
from atlas.store import lesson_rules as rules
from atlas.strict_json import parsed

if not os.environ.get("ATLAS_HOME", "").strip():
    sys.exit("Set ATLAS_HOME to the run's home (.verify/<run>/home).")


async def main(tries: int) -> None:
    model = side_model(client_from_config())
    if model is None:
        sys.exit("No model key.")
    now = datetime.now(UTC)
    with closing(db.connect()) as database:
        lines = cards_log.lines(database, (now - rules.WINDOW).timestamp(), now.timestamp() + 1)
        material = rules.prepare(
            lines, lessons.read(), lessons.removed_by_user(), zone=rep_timezone() or UTC, now=now
        )
        preferences = review._preferences() or []
        checks = heartbeat_file.checks()
        shown = offers.shown(database, now.timestamp())
        for n in range(tries):
            reply = await model.transport.reply(
                review.request(material, preferences, checks, model, shown)
            )
            answer = parsed(reply.text)
            proposed = offers.answered(answer)
            verdict: object = None
            if proposed is not None:
                judged = offer_rules.judged(
                    offer_rules.Material(
                        dict(material.cards),
                        lines,
                        material.lessons,
                        preferences,
                        checks,
                        offers.drafts(database, lines),
                        lesson_offer_cards.made(database),
                        now.timestamp(),
                    ),
                    proposed,
                )
                verdict = judged if isinstance(judged, str) else judged.said
            print(
                json.dumps(
                    {
                        "try": n + 1,
                        "edits": answer.get("edits"),
                        "offer": answer.get("offer"),
                        "code_says": verdict,
                    },
                    indent=1,
                    ensure_ascii=False,
                )
            )


asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 1))
