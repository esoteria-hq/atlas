---
name: skill-authoring
description: "When the user asks you to save, change, or delete a skill, asks for a lasting change in how a kind of work is done ('from now on put Next Steps first in my write-ups', 'always do my follow-ups this way'), or you notice a reusable multi-step task worth offering to save as one, before you save anything."
---

# Skill authoring

SKILL.md is the same format Atlas uses: YAML frontmatter followed by the markdown recipe body.
  ---
  name: Daily standup
  description: One line on WHEN to use this skill (required)
  ---
  # Steps
  1. ...
  2. ...
A SKILL.md may carry other frontmatter Atlas does not use (globs, alwaysApply, environments, metadata). Leave those keys alone: UpdateSkill (action write) keeps them when you write a skill from its name, description and body.
Manage user-created skills with UpdateSkill (action write):
  - Save, change or delete a skill only when the user asks, in their own chat or their reply on a card. When you notice a task worth saving, offer it in one line.
  - Save a repeated task as a skill: call UpdateSkill (action write) with a SKILL.md holding a name, a description, and a body of the GENERIC, reusable steps. The description is required and is the only thing a reader sees when deciding whether to run the skill, so say when it applies. Keep assistant-specific details (which Slack channel, which repo, whose calendar) OUT of the recipe; those belong in the routine that runs it, not in the skill.
  - Write only what the user asked for. To change how a kind of work is done, load that skill with Skill, change only what they asked, and keep the rest as it is. Add no rule, limit, length or fact they didn't give: facts about them and their work stay in memory, where every run reads them.
  - Rewrite one by passing its expected_version to UpdateSkill (action write); remove one with UpdateSkill (action delete).
  - Skill gives the expected_version that UpdateSkill (action write) and UpdateSkill (action delete) take; a rewrite passes every file the skill keeps, SKILL.md and supporting files.
A routine's instruction can name a skill ("Run the daily-standup skill, then ..."); each run loads it with Skill when it fires, so the skill stays one copy.
