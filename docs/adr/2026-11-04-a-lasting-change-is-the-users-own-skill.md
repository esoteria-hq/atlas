# A lasting change is the user's own skill

Supersedes `docs/adr/2026-10-29-brief-notes-amend-personal-brief-skills.md`.

A lasting change the user asks for in how a kind of work is done ("put Next Steps first in every
write-up", "always do my follow-ups this way") is saved as the user's own version of the skill
that does that work, as Grok Bot does: UpdateSkill writes it, starting from the built-in loaded
with Skill and changing only what was asked, and keeps the built-in's other frontmatter (a brief's
`sources`). The version loads wherever the skill loads: a chat's write-up, the brief's own run,
Compose, a routine. Brief notes are retired. They reached only a brief's own run, so the
2026-11-03 verification saw a saved "Next Steps first" note ignored by the next write-up done in
chat, and a follow-up preference go to memory instead, two routes that disagreed. Which meetings
get a pre- or post-meeting brief stays a switch (`UpdateBriefNotes` `set_meetings`), checked in code
before a run starts. Notes kept before this move into the user's version of their brief's skill
once, at engine start (`api.brief_notes_moved`).

The trade-off the 2026-10-29 decision avoided comes back: a user's version replaces the built-in
whole, so it stops getting Atlas's later improvements to that skill until they remove it
(UpdateSkill delete brings the built-in back). One route the model can't miss is worth more than
keeping every user's copy current.
