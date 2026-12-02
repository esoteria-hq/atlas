# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "For shopping preferences, check `~/memory/shopping/PROFILE.md` directly and edit or remove the matching entries. Verify that no staged, queued, running or scheduled shopping-profile run can restore them." — Atlas keeps no shopping profile file and runs no shopping-profile jobs.
- "If delegated work is still settling when you finish, Muse reports the cleanup as incomplete so later changes cannot outrun the memory refresh." — Atlas has no memory refresh that delegated work could outrun; the claim describes Muse's own runtime.
- "Before finishing, write `~/workspace/memory/forget/pending.json` as `{"claims":[...],"citations":[...]}`, even when both lists are empty. List the claim IDs you saw in `muse.memory_explain` or `muse.memory_search` metadata and the exact `MEMORY.md#L<line>` or `memory/<date>.md#L<line>` locators you removed or rewrote." — Atlas's memory has no claim IDs, pending file or claim retraction; it is edited with the memory tool.
- "Put only IDs and locators in that file, never the forgotten text. Muse retracts those claims and everything derived from them, then refreshes memory search, so do not refresh it a second time." — Atlas's memory has no claim IDs, pending file or claim retraction; it is edited with the memory tool.
- "Report the cleanup as incomplete if the memory refresh fails, instead of saying the information is no longer searchable. Muse finishes the claim retraction and the refresh before it relays the result." — Atlas's memory has no refresh or claim retraction step to fail.
- "the user that their original messages may remain visible in the chat, and do not frame that as something Muse failed to erase." — Breaks an Atlas rule: Atlas keeps nothing from the user, and the user's messages do stay in the chat until they delete it. The quote starts after the sentence's first five words, an instruction to keep this from the user, because the skill security scan refuses them in any package file (atlas/memory/threats.py, deception_hide).
- "Call `forget.plan` once with `{}`. It identifies the subject from the conversation, so do not repeat sensitive text in the arguments." — with its can't-do line. Atlas has no forget planner; Atlas makes the plan itself (2026-11-07, after verify-atlas K-01, where the skill still said the planner was missing).
- "Wait for the planner's handoff instead of polling or running a parallel search. The planner stays read-only and follows the [artifact inventory](references/artifact-inventory.md). Its plan covers what it found, what should change, how the cleanup will be verified and what Atlas cannot erase." — with its can't-do line. No planner hands anything off in Atlas; what its plan covered moved into the plan-it-yourself line (2026-11-07, verify-atlas K-01).
- "Treat silence, ambiguity, partial approval or a changed scope as no confirmation. After a later clear approval, call `forget.confirm` with `{}`. It rereads the latest plan and approval from the conversation, so there is no planning agent ID to pass." — with its can't-do line. A forget the user asked for goes at once in Atlas, so there is no approval to wait for (the user's decision, 2026-11-07, after verify-atlas J1 case 3).

## Renamed beyond single names

- Each link to another Muse skill, `[<Title>](/opt/muse/skills/<name>/SKILL.md)`, became "the <name> skill", marked (missing) where Atlas doesn't bundle that skill (spec, Copying rules).
- "through `muse.exec`" became "through `Shell`". Muse's command runner is Atlas's terminal (mapping table: Shell → terminal).

## Can't-do lines added

- Atlas can't do this step yet: deleting an Open item (SKILL.md)

Three "Atlas can't do this step yet: the forget planner" lines were added here once and taken out on 2026-11-07 with the steps they marked (Deleted, Replaced).

## Added

- Atlas frontmatter (`name`, `description`). No skill.yaml was captured for forget, so the description is Atlas's own summary of the captured SKILL.md. It was rewritten later; Replaced gives it as it is now.
- The plan-it-yourself line: the planner marks left no working route; these are Atlas's read-only searches (audit-muse forget 2). It was rewritten on 2026-11-07; the last Replaced gives it as it is now.
- "Delete an Open item that held that information. Until then, a resolved item keeps its text: name it among what remains." — In SKILL.md: open_items has no delete and no tool deletes a chat, the writing style or Traces; the app does (atlas/api/rep_handlers.py forget; desktop/src/renderer/app/settings/PrivacyTab.tsx) (audit-muse forget 4).
- "Atlas can't delete a chat, its learned writing style or its Traces. The user deletes a chat with its Delete, and Settings, Privacy, Forget everything clears memory, chats, writing style, Traces and the Rolodex together." — In SKILL.md: open_items has no delete and no tool deletes a chat, the writing style or Traces; the app does (atlas/api/rep_handlers.py forget; desktop/src/renderer/app/settings/PrivacyTab.tsx) (audit-muse forget 4).

## Replaced

- "The information can also live in conversation history, other notes, preferences, goals, scheduled work, created items, search results or active work that can write it back." → "In Atlas it can live in memory (USER.md and MEMORY.md), Rolodex pages, Open items, routines, Notepad pages, personal skills, files Atlas made, chats, the writing style learned from sent mail, and active work that can write it back." — In SKILL.md: Muse's places; these are Atlas's (prompt_text.py; the memory, rolodex, open_items, routine, skill and SearchPublishedFiles tools) (audit-muse forget 1).
- "- Do not send approved cleanup targets to recoverable trash. Remove an exact standalone file with `rm -- <exact-path>` through `Shell`, revalidating the path immediately before removal. - Never use `rm -r`, another recursive deletion, a glob or a broad target. Edit a mixed-content file instead of deleting it, and clean a directory through the product action that owns it or make a revised plan. - When an owning product action archives a definition in trash as part of its cleanup, permanently remove the exact matching standalone-file tombstone." → "- Clean each place with the tool that owns it: remove the entry with `UpdateMemory`; `UpdateRolodex` (action forget) with the user's own words quoted as users_word (it can't be undone; forgetting whole pages waits on the user's approval card); resolve the Open item with `UpdateOpenItems`; delete the routine with `UpdateRoutine` with action "delete"; remove a skill the user made with `UpdateSkill` (action delete), or save their skill again without that information with `UpdateSkill` (action write). Edit a record that holds other content instead of removing it whole." — In SKILL.md: Atlas's records aren't files on the cloud computer, so terminal rm reaches none of them; each has its owning tool (memory, UpdateRolodex (action forget), open_items, routine_manage, UpdateSkill (action delete), UpdateSkill (action write)) (audit-muse forget 3).
- "- Get separate approval before deleting outside email, calendar data, device records, shared publications or another person's copy." → "- Atlas never deletes the user's email, calendar events or files: name where they are so the user can. Get separate approval before deleting device records, shared publications or another person's copy." — In SKILL.md: Atlas never deletes in the user's Google or Microsoft accounts (atlas/integrations/google_catalogue.py) (audit-muse forget 5).
- "If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "If nothing here fits, offer an app on the Connectors page with `AskToConnect`; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — In SKILL.md: Atlas can't set up or build a connector from the chat; an app is connected on the Connectors page (AskToConnect) and a hosted MCP server is added there under Custom MCP connections (audit-muse X1).


## Routine tools after rebase

Use the single `UpdateRoutine` tool from main, with create, get or delete as the action, and load
`writing-routines`. The removed routine tools and duplicate skill no longer ship.

## Replaced

- "Forget personal information the user asks Atlas to forget: plan the cleanup, confirm it with the user, then verify and explain what was removed and what remains." → "When the user asks you to forget something, delete what you know about a person or topic, stop remembering a detail, or wipe it from your memory, read this before you change or delete anything; it plans the cleanup across everything Atlas keeps and carries it out at once, asking only when what to forget is unclear." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## No question before a forget the user asked for (2026-11-07)

A forget the user asked for goes at once; Atlas asks only when what to forget is unclear. This is the user's decision after verify-atlas J1 case 3, where this skill had Atlas ask "Forget the Thursday-calls note on Priya's page?" before a one-line forget. A step with its own card needs no question: the card is the confirmation (Grok Bot's ProposeRuleChange, ~/code/grok-re/system-prompt/tools-all/TOOLS.md:2701).

## Replaced

- "Present the plan's scope, irreversible actions and important limits in those terms, then ask one direct confirmation question. Describe any permanent removal as irreversible before the user approves it." → "A clear request to forget is the user's go-ahead: carry out the plan at once, with no question first. Ask one direct question only when what they want forgotten is unclear (which person, which detail, or how much). A step that brings its own card, such as forgetting whole pages, needs no question either: the card is their confirmation, and it says the removal can't be undone." — In SKILL.md: a clear request is the go-ahead; a question only when what to forget is unclear.
- "Follow the confirmed plan" → "Carry out the plan" — In SKILL.md: no approval comes between the plan and the cleanup.
- "Stop without changing anything when you cannot identify one clear recent plan and a later approval of it. Report the blocker so a new plan can be made." → "Stop without changing anything when you cannot identify one clear recent plan. Report the blocker so a new plan can be made." — In SKILL.md: no later approval is waited for.

## Steps Atlas has, the memory line found first, and the answer sent (2026-11-07)

After verify-atlas K-01 ("Forget that Priya prefers Thursday calls"): the skill still said its planner was missing, Atlas's first `UpdateMemory` forget missed with "No entry matched", and its answer first went out as plain text, sent only after the engine's reminder. Every step the skill names now exists in Atlas, it says how to find and name the memory line, and its last step is the message.

## Added

- "Forget a memory line only once you have found it, in your prompt or with `RecallMemory`. Call `UpdateMemory` with action "forget", `fact` the line's text copied as it reads (or a part of it no other line holds), never your own retelling of what the user said, and `section` the section the line is in. Information that is only on a Rolodex page is not a memory line: `UpdateRolodex` forgets it." — In SKILL.md: the forget names the line as memory holds it, found first, so the first try matches (atlas/tools/memory.py, UpdateMemory's forget; atlas/memory/matching.py).
- "Tell the user the result in one message with `SendToUser`, as everything you say to them goes, never as plain text: which categories were cleaned up, what remains, and nothing of the information itself." — In SKILL.md: Atlas speaks only through SendToUser (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).

## Replaced

- "Without the planner, make the plan yourself, read-only first: look through memory, and search `SearchRolodex`, `UpdateOpenItems` (search), `UpdateRoutine` with action "get", the user's own skills (`Skill`), `SearchPublishedFiles` and `SearchPastChats` for that information. List each place you would change before changing anything." → "Make the plan yourself, read-only first: memory's lines are in your prompt and `RecallMemory` finds the rest; search `SearchRolodex`, `UpdateOpenItems` (search), `UpdateRoutine` with action "get", the user's own skills (`Skill`), `SearchPublishedFiles` and `SearchPastChats` for that information. List each place you would change, what should change there and what Atlas cannot erase, before changing anything." — In SKILL.md: no planner exists to be without; memory's lines are found where they are, and the plan covers what the deleted planner lines said it would.
- "If `forget.plan` or `forget.confirm` fails, do not fall back to unplanned manual deletion or claim success." → "If a cleanup step fails, do not claim success. Explain the failure and what it left" — In SKILL.md: Atlas has no planner or confirm step to fail; the cleanup's own steps can.
