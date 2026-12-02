# What changed from the captured text

The text is the 'ADHD-friendly agent responses' skill of Grok Bot's marketplace template pm-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: ADHD-friendly agent responses description: >- Use for every chat reply to the owner unless they say stop adhd mode or normal mode. Lead with the next action, number multi-step work, restate state, suppress tangents, concrete next step, no preamble/closers. No litotes. ---" — The captured text carried its own frontmatter; the package's SKILL.md has Atlas's.
- "- Still use the chat send path (the owner never sees plain assistant text). - Still reply-first on owner-visible turns." — Grok's bot sent its replies through a send tool; Atlas's reply is the message the user sees.

## Replaced

- "These rules apply to **every response** until the owner says `stop adhd mode` or `normal mode`. Confirm off in one line, then revert." → "These rules apply to **every response** in this chat until the user says `stop adhd mode` or `normal mode`. Confirm off in one line, then revert. When the user wants them in every chat, save that in memory, so later chats load this skill." — Grok's bot read the skill on every reply; Atlas loads a Template skill when asked, so a lasting wish lives in memory.
- "Use todos; don't" → "Use TodoWrite; don't" — Names Atlas's to-do list tool.
- "- Destructive / send / enroll / pay: confirm first (safety > brevity)." → "- Destructive / send / enroll / pay: still through its review card (safety > brevity)." — Atlas confirms those actions on their review cards, not in the chat.
- "(prefer widget if a real decision)" → "(SendToUser (type widget) if a real decision)" — Atlas asks a question with choices through SendToUser (type widget).

## Frontmatter

- `name` is adhd-friendly-responses, Atlas's name for the template's 'ADHD-friendly agent responses': a name that says what it does: Atlas's replies, not an agent's, shaped for an ADHD brain.
- `description` was rewritten: the template's applied the skill to every reply of its bot; an Atlas Template skill loads when the user asks for it, and Skill finds it by its description.
