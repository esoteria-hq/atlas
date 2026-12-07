# Work

An area's page (`Sales`, `Marketing`, `Finance`, `Operations`, `Make` under Work in the rail) shows what waits on the user there, what Atlas noticed and the area's own board. This file holds the seeds that give a run's Marketing and Sales pages what their boards draw.

## Sub-features

- `marketing-going-out` region `Going out <n>` on Marketing: the cards waiting on the user's yes that message someone, launch a campaign or publish, and that the engine files under Marketing, past the two region `Needs you <n>` shows. A card that does none of those (a CRM change) never shows there.
- `sales-deals-quiet` Sales' region `Deals <n>`: a deal gone quiet says `Gone quiet` and `<n> days ago`, the same days as its `Atlas noticed` tile's sentence (`<deal> has gone quiet: you and <person> were last in touch <n> days ago.`). Both count days on the user's calendar.

## How to get to it (user POV)

- `$V click button Work --exact --in navigation:Atlas`, then `$V click button Marketing --in "group:Work areas"` (or `Sales`).

## Driving it with atlas-verify

Preconditions, in the Linux container (`V=infra/verify-linux/verify`): `$V up --fixture productivity`, `$V seed` (the sample world, `seed-world.py --link`), then `$V exec uv run python .claude/skills/verify-atlas/seed-open-items.py` and `$V exec uv run python .claude/skills/verify-atlas/seed-deal-stages.py`, then `$V reload`.

- [seed-open-items.py](../seed-open-items.py) gives Marketing five waiting cards, each in a piece of Atlas's own work of its own: an email to `editor@saasweekly.example`, two Buffer posts, a Slack message to `#launch`, and the oldest, `Change Wingtip webinar in HubSpot: stage to Qualified`, which sends nothing. A chat's cards never reach Needs you (they are decided in the chat), so the seed makes them as [seed-world.py](../seed-world.py) does. The sample world's cards are all Sales' or Finance's.
- [seed-deal-stages.py](../seed-deal-stages.py) gives Keel's Trial a last touch 20 days ago.

- **Going out.** On Marketing: region `Needs you 5` lists `Email editor@saasweekly.example` and `Create post in Buffer: the winter…`; region `Going out 2` lists `Post in #launch` and `Create post in Buffer: webinar sign-ups…`, and not `Update Wingtip webinar in HubSpot`, which Needs you's page lists under `Today`. `$V rpc approval.list '{}'`: the five cards with `area` `marketing`, no two sharing a `group`.
- **Quiet days.** On Sales: the `Atlas noticed` tile `Trial has gone quiet: you and Dan Keel were last in touch 20 days ago.` and the Deals row `Keel, Dan Keel` ending `20 days ago`; `$V rpc routine.suggestions '{}'` has the same sentence as `deals-gone-cold`'s evidence. Run it before noon on the user's clock too: the table used to say a day fewer then.
- **A Tune check's question** (`area-tune-question`). After `$V fixture connect` and `$V reload`, on Marketing press `Tune`, fill `Tell Atlas what to bring you here` with `Watch Fieldline's pricing page` and `Save` (HEARTBEAT.md gains `- Marketing (Tune): Watch Fieldline's pricing page`). `$V fixture tune-round '{"area":"marketing"}'` ([tune_round.py](../tune_round.py)) keeps an Open item for the check's finding and runs one round now, which starts a Wake-up for it naming Marketing (StartWakeUp's `area`); the Wake-up asks `Fieldline cut its Pro price to $39. Should Atlas draft a reply post?`. Needs you and Marketing's region `Needs you` both show it; `$V rpc execution.list '{}'` gives its card `area` `marketing`, and the Wake-up's chat has `area` `marketing`, `area_from` `atlas` (`$V exec sqlite3 -readonly <profile>/atlas.db "select area,area_from from sessions where id=(select session_id from tasks where toolset='wake_up')"`).
- **Proof.** `$V screenshot work/marketing-going-out`, `work/sales-keel-days`, `$V screenshot work/sales-keel-deals-row button "Keel, Dan Keel"`.

Driven 2026-12-06, run `2026-12-06-07-51-07-35` (Linux container, scripted productivity fixture, 07:52 UTC): every step above; evidence under `work/`.

A Tune check's question driven 2026-12-07, run `2026-12-07-06-34-08-35` (Linux container, scripted productivity fixture): Marketing's `Needs you 1` lists the question and its rail row reads `Marketing, 1 needs you`; evidence under `tune/`. Before the fix (run `2026-12-07-06-32-29-35`, the same steps on that day's main) the Wake-up's chat had no area and Marketing showed nothing.

## Gotchas

- Needs you on an area's page shows its first two cards, newest first among those with no money on them, so a seeded card meant for Going out must be older than two others there, and one meant to show it left out older still.
