# The skill review reads each conversation as it went

Status: accepted (2026-11-25). Amends `docs/adr/2026-11-03-the-skill-review-offers-skills-on-cards.md`.

The weekly Skill review read only the user's first six messages of each conversation, 600
characters each, and the skills Atlas loaded. It couldn't see what Atlas did or said, so it
couldn't tell a skill the user corrected from one that worked, or a correction from a new ask.

Now it reads each conversation as it went: the user's words, the messages Atlas sent them, the
skills it loaded and each other step in the plain words the user's step line gives it ("Looked up
Acme in your Rolodex"; a call through CallDynamicTool as the tool it calls), failed or not, with
what a failed step's result said. A step that only keeps Atlas's own records (the Status line,
its to-do list, a change to its Open items), as each tool declares (`keeps_records`), is left
out: it is never the work a recipe sets. Its failure is left out with it, so "a step failed" is
said, and puts a conversation first, only when a step the review reads failed. A read of its Open items stays ("Checked pending work"),
as that tool declares a read a report Atlas may give the user, and widening `keeps_records` would
change how a run's last words are judged. It also gets what went
wrong in the conversation's runs, from the Run marks they already carry: a thumbs down, the user
cutting in or stopping a run, a failed step, a failed run. Conversations where a skill fell short
come first. A skill fell short when it was loaded and either a run was marked or the user wrote
again after Atlas answered. Past a week's budget of reading (120,000 characters), a conversation
is read by the user's first words alone, as before, so a week of many chats still shows its
repeats.

The card, the thresholds and the one model call stay. Nothing is saved until the user presses
the card.

Why: Perplexity's self-improving skills (their engineering blog, 18 November 2026) read whole
sessions and look first at those where a skill fell short. They report that the users who got
the loop were far more likely to get a skill (72.9% against 6.5%) and that tool failures fell
11%. Those are their own numbers. Atlas already keeps the Trace and the Run marks; the review only
had to read them.

## Considered options

- **Hand the review the whole Trace.** Rejected: tool results run to megabytes a week, and the
  plain-words step with its outcome is what a recipe's fault shows in.
- **An agent run over the conversations, as Perplexity's improvement agent is.** Rejected for
  now: one call with the conversations as they went is enough to see a correction, and the
  2026-11-03 decision's reason (cost against Muse's daily run) still holds.
