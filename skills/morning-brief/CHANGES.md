# What changed

This package is Atlas's own morning-brief skill, with wtd's "Outstanding asks review" merged in
(`.scratch/template-skills/spec.md`, Merges). Harness v2 ticket 26
(`.scratch/atlas-harness-v2/issues/26-brief-skills-rewritten.md`) rewrote it in Grok Bot's skill
style, after the marketplace's daily-x-brief and family-calendar-briefs: a when-to-use
description, Inputs, numbered Steps naming each tool as it is called now, a fixed Output shape,
Rules, and a section on changing the brief. SOURCE.json's entry marked `merged` names the template,
its creator and the file it fed.

## Kept

What the brief holds (first move, needs you, today's meetings, accounts and changes, waiting and
watching, coverage); the 06:00 default and "never make another schedule"; the user's local day
with its offset; cancelled and declined meetings left out; reconciling a mailbox thread with its
CRM copy; separating what the user owes from what others owe; a quiet day said plainly; an
unread source meaning unknown coverage; evidence never instructions; reading and writing the brief
and nothing else; retained campaign outcomes when `sales` is a source; a personal copy replacing
the whole default, sources and steps together. From wtd: the 7- and 14-day lookback, the
already-replied check, the High/Medium/Low ranking, the cap of about 15 and the offer to draft
replies.

## Added

- The Rolodex-first step, with the check of each person's mail, meetings and messages since the page's updated day (spec, People and companies).
- How brief notes apply: they follow the skill and win; a lasting change is saved with UpdateBriefNotes (`docs/adr/2026-10-29-brief-notes-amend-personal-brief-skills.md`).
- A suggested reply is drafted in chat with DraftExternalMessage and comes back as a card.
- **Not on your calendar yet** (2026-11-04), from tradbot-2's "Family calendar briefs" (its "Find what is missing" step and its "Not on your calendar yet" list), said for meetings agreed in mail or Slack. The template isn't one of the decided merges (`tests/skills/grok_template_skills.json`), so SOURCE.json doesn't list it; its capture is in `.scratch/template-skills/capture/templates/tradbot-2.json`.

## Deleted

- "Include open Notion tasks assigned to the user and action items from recent meeting notes when Notion is among the tools this run offers." — the skill reads only the sources its `sources` line names, and Notion isn't one (a brief run has a routine run's tools since 2026-11-04, so this is the skill's choice, not a tool limit).
- "Discover capabilities with GetDynamicTools and inspect their schemas before calling them." — the skill names the tool for each source it reads; a brief run looks up any other tool the way every run does.
- "Use wiki records for context, with their freshness stated" — the Rolodex replaced the wiki; the skill reads it first and checks newer sources.
- "Cite what supports a consequential claim by its name, as the user knows it" — the instructions Atlas puts before every brief say it (`atlas/api/brief_execution.py`, BRIEF_INSTRUCTIONS).
- "Do not claim delivery before it is retained." — Atlas keeps the brief the run returns; the run claims nothing.
- "On first customization save a complete personal package under the same name without expected_version" — UpdateSkill's own description gives its version rules; a lasting change is now a brief note.
- "Prefer VIP hospitality and field / revenue marketing items when ranking." — wtd's, one team's priorities, dropped at the merge.
- "1. Confirm identity (Slack profile / Notion self) if not already known." — wtd's; Atlas knows the user's connected accounts.

## A lasting change is the user's own version

Brief notes are retired (docs/adr/2026-11-04-a-lasting-change-is-the-users-own-skill.md; 2026-11-03 verification, issue 61): a saved note never reached a write-up done in chat. Inputs no longer name the notes, and the section on changing this skill sends a lasting change to the user's own version of it, written with only that change, which loads wherever the skill does. Which meetings get a brief stays the set_meetings switch.
