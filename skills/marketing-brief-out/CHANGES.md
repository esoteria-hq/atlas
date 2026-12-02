# What changed from the captured text

The text is the 'brief-out' skill of Grok Bot's marketplace template product-marketer, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- ", whether a teammate bot exists or not" — Grok's bot handed briefs to teammate bots; Atlas has none.

## Replaced

- "Write /workspace/marketing/briefs/<date>-<page>-lp-brief.md:" → "Write `marketing/briefs/<date>-<page>-lp-brief.md` in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its marketing files in its own workspace folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.
- "Write /workspace/marketing/briefs/<date>-<campaign>-ads-brief.md plus the ads deliverable from draft-copy:" → "Write `marketing/briefs/<date>-<campaign>-ads-brief.md` beside it, plus the ads deliverable from the `draft-copy` skill:" — Grok's bot kept its marketing files in its own workspace folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.
- "1. Scan teammate profiles for a bot that does the job: one that ships website changes, one that runs paid campaigns. There is no agent-listing API, so read the profiles. 2. If one exists, offer it to the user first: "Ready to send the page brief to the bot that ships site changes?" After a yes, send a short message with SendToAgent plus the file path on the shared box. Keep the message short, the file carries the detail, and read any reply on a later turn. Never wait or poll inside the same turn. 3. If none exists, deliver the same brief to the user in chat with the file attached. Nothing about the brief is degraded by a teammate being absent. 4. Never block on a teammate. Never treat a teammate's reply as approval to publish or to spend." → "Deliver the brief to the user in chat with the file attached. When they want it sent to the person who ships site changes or runs paid campaigns, draft the message with the file attached; it goes out only through its send review card. Never treat anyone's reply as approval to publish or to spend." — Grok's bot handed briefs to teammate bots with SendToAgent; Atlas has none, so the brief goes to the user, and a message to a person goes through its send card.
- "Merge, publish, and spend need the user's explicit yes in the same conversation. A teammate bot cannot give that yes on the user's behalf, and this bot never asks one to." → "Merge, publish, and spend each need Atlas's own card for that action, which only the user decides." — Atlas gates a merge, a publish or spend on its action card, not on a yes in the chat; there are no teammate bots.
- "run learn-from-shipped on it." → "run the `copy-learn-from-shipped` skill on it." — Atlas's name for the template's learn-from-shipped.
- "sent to a teammate after the user's yes, or handed to the user." → "handed to the user, or sent to the person they named." — Atlas has no teammate bots.
- "Send a brief to a teammate without the user's yes." → "Send a brief to anyone except through its send review card." — Atlas sends through the send's review card.

## Frontmatter

- `name` is marketing-brief-out, Atlas's name for the template's 'brief-out': a name that says what it briefs; `brief-out` only made sense inside its bot.
- `description` was rewritten: the template's offered the brief to teammate bots; Atlas has none, so the brief goes to the user.
