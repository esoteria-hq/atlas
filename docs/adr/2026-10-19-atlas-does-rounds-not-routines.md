# Atlas does rounds, not routines

Status: accepted (2026-10-19); built by `.scratch/proactive-rounds/`. Amended by
[The round starts Wake-ups](2026-11-05-the-round-starts-wake-ups.md): an item that needs work now
gets a Wake-up the round starts, which does the work and brings the card; an item's own check is
for a later date. Amended by
[The Round never reads money apps](2026-11-18-the-round-never-reads-money-apps.md): the round
never goes over the user's money apps, and nothing it starts reads them unasked.

Besides the instant notices from the eight apps, Atlas does a round every hour through the rep's
day: one open-ended run that goes over all Open items and then every connected app since it was
last looked at, and picks up whatever is worth doing. The 8pm pass is removed; the day's last
round does its job. This reverses "Atlas never checks an app on a timer" (`.scratch/proactivity-wiring/spec.md`
decision 1, and the opening of `2026-10-17-the-route-broker-routes-notices-by-verified-accounts.md`).
The objection behind it was to proactivity built as fixed routines, old Atlas's design, not to
Atlas looking on its own. Notices alone never reach an app that can't send one (CRMs, Notion, the
vendor MCP apps), and never show that something *didn't* happen, such as a reply still owed after
three days. A round follows no recipe: Atlas decides what to read. It triages into Open items,
and each item's own check does the work and brings the card. So every card Atlas brings on its own
belongs to an Open item, and a round and a Wake-up don't redo each other's work.

## Considered options

- **Instant only (as before):** most connected apps stay blind, and so does silence.
- **Per-app polling into observations (old Atlas's 10-minute poller, the 15-minute checking removed on 2026-10-17):** a fixed reader per app, a change feed for every product, and noise into Wake-ups. It also misses "nothing happened".
- **A saved routine per app or per rep:** the routine-shaped proactivity being moved away from, with a tile the rep never asked for.

## Consequences

Open items is now the record of everything the rep has going on, short or long, until it's over
(amending `2026-10-14-open-items-track-unfinished-outcomes.md`: no unfinished obligation is
needed, but it still needs a real end). Chat and Compose add to it. Lasting truths stay in memory.
About 12 more model runs per rep per day, absorbed by the flat plan.
