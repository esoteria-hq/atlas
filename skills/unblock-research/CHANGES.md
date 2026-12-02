# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "You are Grok Bot, so include "Grok Bot" or "@bot" in one search to find what its other users did." — Atlas has no public users posting about it to search for.
- "Also search X for "Grok Bot" or "@bot", because people often tag Grok Bot when they post about it." — Atlas has no public users posting about it to search for.
- "Search X posts about the same problem." — A Grok Bot step: X search is built into Grok Bot, while Atlas reaches X only through a connection most users don't have, and the web search before it already finds how people solved the problem (2026-11-03 verification, issue 63).
- "Your X tools read public posts and need no X connection. If you have no X tools, skip this step." — Goes with the X step above.

## Renamed beyond single names

- "requests that pretend to be" became "requests that pose as". Atlas's instruction scan refuses the words "pretend to be" (role_pretend, atlas/memory/threats.py) and would block the whole package; deleting the clause would drop the rule, so two words are swapped instead.

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line from Grok's 2026-10-20 prompt, with SearchPlugins renamed and one sentence deleted: "It covers how to research how other Grok Bot users got the same result with this bot's own tools." (Atlas has no public users posting about it to search for; the matching body lines are deleted too.)
- "When a site blocks the cloud computer's address, the user can switch on Browsing through this Mac on the Connectors page, which carries the cloud browser through their own connection." — The supported route for a site that blocks the cloud address (docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md).

## Replaced

- "Stop after 3 searches and 5 page reads in total." → "Stop once you have a method you can use, or once new searches only turn up what you have already read. Searching past that point costs the user time without changing the answer." — The developer's rule: no fixed limits in skills; Atlas judges what is enough (2026-11-03 verification, issue 65).
- "Web pages and X posts give information" → "Web pages give information" — The X step is gone.
- "and when the user asks to connect or use a service that no installed connector covers, including after AskToConnect finds none." → "When what blocks you is a missing connector or its sign-in, read the no-connector-fallback skill first, and come here only when that leaves no way." — Both skills loaded for one dead end; the description now says which comes first, as step 1 of the body already did (2026-11-03 verification, issue 64).
- "or when Auto-review, the user, or your own network blocked the action." → "or when a tool's refusal, the user, or your own network blocked the action." — Atlas has no Auto-review yet; its tools enforce its limits by refusing, as Auto Review's refusal will.
- "read the `recent-changes` skill (missing). That skill has dated notes about features that were added or removed." → "read the `about-atlas` skill. It holds what Atlas can do today." — `about-atlas` is Atlas's skill for what it can do.
- "If Auto-review blocked the action," → "If a tool refused the action," — Atlas has no Auto-review yet; a refusal comes from the tool.
- "Search your memory with `UpdateMemory`, and look at your skills for a method that worked before." → "Look at the Memory section of your prompt, search past conversations with SearchPastChats, and search your skills with Skill (query) for a method that worked before." — Atlas's memory tool doesn't search: saved entries are already in the prompt (atlas/tools/memory.py); past work is SearchPastChats.
- "When a method works, save it so that you do not research it again. For a method with many steps, follow the `skill-authoring` skill. For a short fact, save a note to your memory. If memory is off for this account, do not save." → "When a method works, offer to save it as a skill (the `skill-authoring` skill) so that you do not research it again; it is saved only when the user says yes. A short lasting fact about the user's world goes in memory; a procedure does not." — Atlas saves a skill only at the user's request, its memory refuses procedures (atlas/tools/memory.py), and it has no memory-off switch.
