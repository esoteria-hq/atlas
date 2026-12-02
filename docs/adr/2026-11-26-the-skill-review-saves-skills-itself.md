# The skill review saves skills itself

Status: accepted (2026-11-26). Supersedes
`docs/adr/2026-11-03-the-skill-review-offers-skills-on-cards.md`; keeps how the review reads each
conversation (`docs/adr/2026-11-25-the-skill-review-reads-each-conversation-as-it-went.md`).

The weekly Skill review no longer offers a skill on a "Save as a skill?" or "Update this skill?"
card. For each suggestion code keeps (the same checks as before: real requests, a free name or the
user's own skill, not saved or offered before), the review saves the skill at once, through the
same install a pressed card used (`skill_suggestions.save_now`, `skills.management.install`, which
scans it). An update saves only over the version the review read before its model call, so a skill
the user changed meanwhile is never overwritten, and a new skill whose name was taken since saves
nothing.

Each save keeps a `skill.save` row as the record of what Atlas did. It is made and finished in one
transaction (sent with the skill's id, or failed with why), so it is never pending: no Needs you
entry, badge, notification or `approval.update` event. Every list of cards leaves it out
(`store.review_visibility`), a failed one is never a stuck card, and its money check is set aside.
What Atlas did shows it Done for you, on Atlas's own say-so, never in Today's output, in words with
no skill in them: `Learned how to do “Renewal account summary”`, `Improved how to do “Weekly
pipeline email”`, or `Couldn't …` with the reason, the job named as the review called it in the
user's words (`called`, "Renewal one-pager"). Its About line is the review's why; once undone, the
row reads `Undone: learned how to do …` and its About line what is true now (`Atlas forgot how to
do …`). A skill saved in a chat is Done for you too, its receipt leading to the chat. The app
never shows skills (`docs/adr/2026-10-12-the-app-never-shows-the-llm-wiki-skills-or-projects.md`).

The record carries an Undo (`trail.undo`, keyed per press). Undoing a new skill removes it, and
undoing an update puts back the SKILL.md it replaced, each only while the skill is still the
version Atlas saved; otherwise nothing changes and Undo says so. The save keeps what Undo needs in
the row's payload (`saved_version`, and an update's `replaced` SKILL.md with its version). That
the Undo took is kept in the row's outcome (`outcome.undone_at`), and an update the user undid is
not saved again. Only the user's press undoes; the model has no tool for it.

A "Save as a skill?" card made before this change still waits and still saves on its press.

Why:

- The user decided Atlas should never ask them about skills.
- Grok Bot saves skills itself: "Saving a skill is a normal autonomous action, the same way you
  manage memory and routines: … just write it and then mention it to the user"
  (`~/code/atlas-studies/grokbot/skills/managed/skill-authoring/SKILL.md:14`). Its review card
  was the one place Atlas asked about a skill.
- The Undo is the user's control. A skill changes only how Atlas does work for the user, reaches
  nobody and is put back in one press, so a card before it costs more than it protects.

The review's instructions also take Grok Bot's rule from the same line ("Keep
assistant-specific details … OUT of the recipe"), in sales words: the details of one chat (which
customer, which deal, which amount, which person, which date) stay out of the recipe. A live run
had copied them into a new skill.

## Considered options

- **Keep the card.** Rejected: the user decided against it.
- **A new table for the review's saves.** Rejected: the `skill.save` row already words the record
  on What Atlas did (`store.trail_cards`) and is what the review reads to avoid saving a skill
  twice; hiding it from the lists of cards is one predicate.
- **A new card status for undone.** Rejected: it means rebuilding the approvals table and its
  lifecycle for one kind. The outcome column already holds what became of a done card since
  (`approvals.keep_outcome`). A payload field would queue the card's money check again (the
  `financial_approval_update` trigger) and count as a change to the card's words.
