"""Seed for a babysat pull request that merged (ESO-550): a "Babysit the login fix" routine
watching acme/private#12, then GitHub's delivery saying it merged, as the GitHub App's webhook
keeps one. The engine's own look starts the close's run within a second. Run on a scripted
fixture after `fixture model-fails '{"status":400,"words":"Keep the login redirect a 302"}'` to
fail that run; prints the routine.

    infra/verify-linux/verify exec uv run python .claude/skills/verify-atlas/seed-babysat-close.py
"""

import json
import os
import sys
import time
from contextlib import closing

from atlas.store import connections, db, github, github_events, routines

if not os.environ.get("ATLAS_HOME", "").strip():
    sys.exit("Set ATLAS_HOME to the run's home.")

REPOSITORY = 1
PR = 12
trigger = {
    "kind": "github",
    "repo": "acme/private",
    "repository_id": REPOSITORY,
    "events": ["review-approved", "pr-merged", "pr-closed"],
    "pr": PR,
}
merged = {
    "action": "closed",
    "number": PR,
    "pull_request": {
        "number": PR,
        "title": "Keep the login redirect a 302",
        "html_url": f"https://github.com/acme/private/pull/{PR}",
        "user": {"login": "octocat"},
        "merged": True,
        "head": {"ref": "fix-login", "sha": "abc1234"},
        "base": {"ref": "main"},
    },
    "repository": {"id": REPOSITORY, "full_name": "acme/private"},
    "installation": {"id": 7},
    "sender": {"login": "octocat", "type": "User"},
}

now = time.time()
with closing(db.connect()) as database:
    account = connections.save_connection(
        database, provider="github", address="octocat", name="Octocat", scopes=(), now=now - 60
    )
    github.select(database, account.id, [REPOSITORY])
    trigger["connection_id"] = account.id
    routine = routines.save(
        database,
        routine_id=None,
        name="Babysit the login fix",
        instruction="Look over what changed on the pull request and tell me what needs me.",
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=None,
        now=now - 60,
        trigger_json=json.dumps(trigger),
        description="Keeps an eye on the login fix's pull request until it lands.",
    )
    github_events.receive(
        database,
        github_events.Receipt(
            connection_id=account.id,
            delivery_id=f"verify-merged-{now:.0f}",
            event="pull_request",
            action="closed",
            repository_id=REPOSITORY,
            full_name="acme/private",
            pull_request=PR,
            head_sha="abc1234",
            payload=json.dumps(merged),
        ),
        now=now,
    )
print(json.dumps({"routine": routine.id}))
