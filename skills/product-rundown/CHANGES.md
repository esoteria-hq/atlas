# What changed from the captured text

The text is the 'product-rundown' skill of Grok Bot's marketplace template startup-qa-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "Shipped: if they have a sales or marketing teammate, offer once to send it what shipped, by role, so it only sells what's live." — Atlas has no teammate bots.

## Replaced

- "Send it unchanged as one SendToUser text, then report.md as an attachment unless the day was quiet." → "Make it your reply unchanged, and attach report.md (PublishFile, then the file on a MEDIA: line) unless the day was quiet." — Atlas's final reply is the message, and a file reaches the user through PublishFile.
- "Bugs: with settings.triage set, send each bug in handoff to that teammate with SendToAgent, priority true: title, repro steps, expected and actual, where, when, and what the shot shows, since my files don't travel. Then qa.py sent <id>. No teammate: the bug lines are copy-ready for the user." → "Bugs: the bug lines are copy-ready for the user: title, repro steps, expected and actual, where, when, and what the shot shows. When the user has filed one, qa.py sent <id>." — Atlas has no teammate bots (.scratch/template-skills/spec.md); the bug lines go to the user.

## Added

- "qa.py is the helper of the `product-walk` skill (scripts/qa.sh): load that skill with Skill first. Run every `qa.py <command> <arguments>` below with RunSkillHelper: name product-walk, entrypoint scripts/qa.sh, and the command and its arguments as arguments. scripts/qa.sh runs scripts/qa.py with its state in ~/startup-qa on the cloud computer, so the settings, surface map, findings and decisions carry from one walk to the next." — Grok's bot installed qa.py into its own folder from the qa-scripts skill's code block and ran it with python3; in Atlas the helper ships in product-walk's scripts and runs through RunSkillHelper, which copies it into a fresh folder each call, so the wrapper keeps its state in one place.

## Frontmatter

- `name` is product-rundown, Atlas's name for the template's 'product-rundown'.
- `description` was rewritten: the template's handed bugs to a bug-triage teammate, which Atlas has none of.
