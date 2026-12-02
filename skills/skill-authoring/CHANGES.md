# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "Skills from installed Cursor plugins are real SKILL.md files on your own computer too (their file paths appear in the agent_skills catalog). Read them and any helper files beside them with Read and Shell like any other skill file, but treat them as READ-ONLY. They are managed by installing or uninstalling the plugin in Settings, never by editing the files." — Atlas has no plugins; its skills load with Skill, supporting files included.
- "(cursor namespace)" — Atlas's UpdateSkill (action write) is an ordinary tool, not in a Cursor namespace.
- "when you notice a multi-step task worth reusing (or the user asks)," — Breaks an Atlas rule: Atlas saves a skill only when the user asks for it in their own chat or their reply on a card (spec, Out of Scope; UpdateSkill (action write)'s own check).
- "Saving a skill is a normal autonomous action, the same way you manage memory and routines: for a clearly reusable, unambiguous multi-step task, just write it and then mention it to the user, and only ask first when it is ambiguous whether it is worth saving." — Breaks an Atlas rule: Atlas saves a skill only when the user asks for it in their own chat or their reply on a card (spec, Out of Scope; UpdateSkill (action write)'s own check).
- "Deleting is global (every assistant loses it), so confirm with the user first." — Atlas is one agent for one user; there are no other agents, teams or shared bots. UpdateSkill (action delete) runs only when the user asks.
- "The user can invoke a skill in chat with / or @ (an autocomplete lists them); when they do, that skill's recipe is injected into your turn and you run it." — Atlas's chat has no / or @ skill invocation.
- "When you create or mention a skill, reference it in your reply as a markdown link [name](sand-workflow:<id>) (id is the folder slug); it renders as a clickable pill the user taps to open that skill in Settings." — Atlas has no skill links or Skills page; skills stay internal (skills/README.md).

## Renamed beyond single names

- "other frontmatter Cursor understands and Grok Bot does not (globs, alwaysApply, environments, metadata)" became "other frontmatter Atlas does not use (globs, alwaysApply, environments, metadata)". Renaming Cursor and Grok Bot both to Atlas would not read; Atlas keeps unknown frontmatter as data (skills/README.md).
- "call action "write" with a name, a description, and a body holding" became "call UpdateSkill (action write) with a SKILL.md holding a name, a description, and a body of". UpdateSkill (action write) takes the package's files, SKILL.md among them, not an action argument.
- "Rewrite one by passing its id to action "write"; remove one with action "delete"." became "Rewrite one by passing its expected_version to UpdateSkill (action write); remove one with UpdateSkill (action delete).". Atlas rewrites a personal skill with UpdateSkill (action write) and its expected_version, and removes the personal copy with UpdateSkill (action delete).

## Added

- "Write only what the user asked for. To change how a kind of work is done, load that skill with Skill, change only what they asked, and keep the rest as it is. Add no rule, limit, length or fact they didn't give: facts about them and their work stay in memory, where every run reads them." — A saved personal skill gained "Keep the whole reply under about 90 words" and the user's product from memory, neither asked for (2026-11-03 verification, issue 62). Grok's own skill keeps assistant-specific details out of a recipe; this says the same of what the user didn't ask for.
- Atlas frontmatter (`name`, `description`). The description is the captured catalog line, renamed by the table.
- "Save, change or delete a skill only when the user asks, in their own chat or their reply on a card. When you notice a task worth saving, offer it in one line." — Atlas saves a skill only at the user's request (UpdateSkill (action write) refuses otherwise, atlas/tools/skills.py).
- "Skill gives the expected_version that UpdateSkill (action write) and UpdateSkill (action delete) take; a rewrite passes every file the skill keeps, SKILL.md and supporting files." — A saved package replaces the whole skill, and both tools take the version Skill gives (atlas/tools/skills.py).

## Replaced

- "When you notice a reusable multi-step task worth saving, or the user asks you to save, change, or delete a skill." → "When the user asks you to save, change, or delete a skill, asks for a lasting change in how a kind of work is done ('from now on put Next Steps first in my write-ups', 'always do my follow-ups this way'), or you notice a reusable multi-step task worth offering to save as one, before you save anything." — A lasting change in how a kind of work is done is the user's own version of that skill (issue 61), so it is a moment to load this, in the user's words. Atlas saves a skill only at the user's request; the old description loaded this skill, whose steps save, whenever Atlas noticed a task worth saving.
- "Leave those keys alone: UpdateSkill (action write) preserves them, and hand-editing the file to drop them breaks the skill for whoever shares it." → "Leave those keys alone: UpdateSkill (action write) keeps them when you write a skill from its name, description and body." — UpdateSkill keeps the frontmatter of the skill it writes over, as Grok's does (2026-11-03 verification, issue 62: Skill now returns the body without frontmatter, so the model can't copy keys it doesn't see); Atlas's skills aren't shared.
- "not in the shared template." → "not in the skill." — Atlas is one agent for one user; nothing is shared.
- "A routine can mention a skill inline (e.g. "Run @Daily standup, then ..."); that mention is a pointer you read and run when the routine fires, not a copy." → "A routine's instruction can name a skill ("Run the daily-standup skill, then ..."); each run loads it with Skill when it fires, so the skill stays one copy." — Atlas has no @ mentions; a run loads a named skill with Skill, by the name UpdateSkill (action write) saved it under.
