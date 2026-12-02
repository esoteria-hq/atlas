# The skill review offers skills on cards

Status: superseded (2026-11-26) by `docs/adr/2026-11-26-the-skill-review-saves-skills-itself.md`:
the user decided Atlas should never ask them about skills, so the review saves each skill itself,
as Grok Bot does, and What Atlas did's Undo is the user's control. Was accepted (2026-11-03).

Once a week Atlas looks back over what the user asked it for and offers skills
(`atlas/api/skill_review.py`). One model call, like the memory upkeep's, is given the week's
requests (each conversation the user's own words started, with what they wrote and the skills
Atlas loaded for it), the user's own skills and what was offered before, and answers with at most
two suggestions: a new skill for one kind of job asked for three or more times, or an update to one
of the user's own skills they kept correcting after it ran (two or more requests that loaded it).
Code keeps a suggestion only when its requests are real, a new skill's name is free or an update's
skill is the user's own, and it wasn't offered before, and puts it on a "Save as a skill?" card on
Approvals (`skill.save`, `atlas/approvals/skill_suggestions.py`). Nothing is saved until the user
presses Save skill or Update skill; the press installs it as a skill saved in chat is installed,
scanned first, and an update saves only over the version it was offered for. A new skill is
offered once; an update the user dismissed isn't offered again. A week with fewer than two
requests makes no model call. The chat's in-the-moment offer stays (the `skill-authoring` skill:
"When you notice a task worth saving, offer it in one line").

Why: Muse runs a daily skill review that turns recurring workflows into skills and retires changes
that don't help, but saves them itself, and in the study its folder was still empty after three
days of runs at about 141,000 tokens each. Grok Bot has no review; its bot saves a reusable task as
a skill in the moment, on its own. Atlas saves a skill only at the user's word, so it takes Muse's
look back and Grok Bot's noticing, and lets the user decide on a card, as an "Add rule?" card is
decided.

## Considered options

- **Save skills on its own, as Grok Bot and Muse do.** Rejected: only the user's word saves a
  skill in Atlas.
- **A daily review, as Muse runs.** Rejected: a week shows a repeat; a day rarely does, and
  Muse's daily run found nothing.
- **An agent run over the week's conversations.** Rejected: one model call over the week's
  requests is enough to see a repeat, and costs a fraction of Muse's run.
- **Retiring skills that don't help, as Muse does.** Rejected: the review offers an update to a
  skill the user keeps correcting, and never removes one.
