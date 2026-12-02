# The skill review

The weekly skill review. Moved from `atlas/api/AGENTS.md`.

## The weekly skill review

`skill_review.SkillReview.run` (the `skill.review` job's pass, on a worker of its own beside the
memory upkeep's, `upkeep_jobs.py`, with `create_app(own_work={"skill_review"})`; Glossary: Skill
review; `docs/adr/2026-11-26-the-skill-review-saves-skills-itself.md`) looks once a week (its
job's row, each run in `job_runs`; `skill_review_checks`, its table before, is no longer read and
is dropped later) over the sessions the user's own words
started that week (`store.skill_review.requests_since`, with the skills each loaded). With fewer than
two it makes no model call; otherwise one side call (task and cache scope `skill_review`, the
`memory_upkeep` effort) answers with at most two suggestions, which code keeps only when their
requests are real (three for a new skill, two that loaded the skill for an update), the name is
free (new) or the user's own (update), and it wasn't saved or offered before
(`store.skill_review.offered`, which counts an update the user undid). Each is saved at once
through `approvals.skill_suggestions.save_now`, which installs it with `skills.management.install`
(an update only over the version the review read before its call) and records it as a `skill.save`
row in a session of Atlas's own (source `job`), made and finished in one transaction, so it never
waits: `store.review_visibility` keeps it off every list of cards (`saved_by_atlas` in its
payload), a failed one is dismissed as it fails so it is never a stuck card, and its money check is
set aside (`financial.never_shown`). The run's counts are `requests`, `saved` and `not_saved`.

What Atlas did words it Done for you, `by` own, its About line the review's why, never a skill
(`store.trail_cards`): "Learned how to do “Renewal account summary”", "Improved how to do “Weekly
pipeline email”", or "Couldn't learn …"/"Couldn't improve …" with why. The job is named by the
review's `called`, the user's own words for it with their hyphens ("Renewal one-pager"), else by the
skill's name read plainly (`store.skill_review.called`): a name in words keeps its hyphens, as a
chat's save names it, and only an id's become spaces. Its record carries `undo`, `offered` until
`trail.undo` takes (`docs/guides/api/trail.md`), then `undone`: the row then leads with it
("Undone: learned how to do …", which a row cut short beside the receipt still shows) and its About
line says what is true now ("Atlas forgot how to do …", `store.skill_review.undone_said`), which
the receipt doesn't say again under its Undo; only an Undo that changed nothing says why there.

A "Save as a skill?" card made before the review saved skills itself still waits on Approvals, and
its press saves it with `skill_suggestions.save` (the `skill.save` carrying route), an update only
over the version it was offered for.

To run the review now on a profile, set its job row's next run to now (`skill.review` in `jobs`)
and read the run with `atlas trace show job:<n>`.
