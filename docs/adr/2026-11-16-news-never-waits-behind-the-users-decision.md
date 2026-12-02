# News never waits behind the user's decision

Status: accepted (2026-11-16). Amends
[One answer for where a word about an Open item goes](2026-11-15-one-answer-for-an-items-card.md).

News about an Open item whose card waits on the user's decision (a draft, an action to approve or
a question) no longer joins that card. Joined news is a message the card's work reads when it
carries on, and work waiting on the user carries on only once they decide, so they would decide
on what the news changed. `one_card.where` answers `Withdraw` for such a card, and every refusal
on that path (a result, a question, a `join_card`) says the same thing. If the news changes what
the card asks or makes it unnecessary, the run with the news withdraws the card (`withdraw_card`,
saying what changed) and publishes its own card with what holds now, with a corrected draft if
one is still needed. Otherwise it records the news on the item and ends with no card. When the
user is working on that card (discussing it, or a draft they edited), it isn't taken from them:
the news goes on it as a note they read after what it says (`card_redos.note`), as the tidy-up's
redo of such a card already did. Naming the one draft or action a live card's work waits on, by
its approval id, names that card: the card is withdrawn with its work stopped first, so that work
never wakes to redraft beside the run that took the draft back.

A reply drafted, sent or saved in a thread where other work's card waits on the user's decision
is news for that card too, and goes the same way (`open_item_runs.beside_a_waiting_card`, asked
before the call runs): refused with `one_card.where`'s answer, so the run withdraws that card
saying what changed and then drafts, or records the news and ends. A run that waited for other
work and carries on can no longer replace the draft that work left waiting: in live runs
`2026-11-15-20-02-39-56862` and `2026-11-16-05-31-02-43838` the run carrying on drafted again
at once on Dana's thread, and the waiting draft, which already said the form came back signed,
was taken back.

Why: in live runs `2026-11-15-19-46-15-40107` and `2026-11-15-21-03-19-56892`, Dana's reply draft
promised the signed order form "by Friday" and waited on the user. DocuSign's "All parties have
completed" then woke Atlas, and its run gave the news to the draft's card with `join_card`. The
news sat in that card's session, and the draft on Needs you stayed as it was. In run
`2026-11-15-21-22-35-75457` DocuSign's run took Dana's draft back by its approval id instead.
That dismissed only the draft and told Dana's work, which woke and redrafted beside it: four
drafts to Dana, three of them dismissed, and a draft to Priya on Dana's card.

This is the redo the tidy-up already does
([A draft ends with its card and is never redone](2026-11-11-a-draft-ends-with-its-card-and-is-never-redone.md)):
the old card withdrawn saying what changed, then a new card from new work. With one run per Open
item ([One run per Open item at a time](2026-11-15-one-run-per-open-item.md)) the run bringing the
news is the only one at work on the item, and work waiting on the user holds nothing, so it can
withdraw that card.

## Considered options

- **Wake the waiting card's work now to redo its own draft.** Rejected: the draft's work is held
  in the draft's review. Waking it means ending that review for it, and then its work redrafts
  unasked. The 2026-11-11 ADR keeps a redo for new work with its own card and review.
- **Show the joined news on the waiting card as a note.** Kept only for a card the user is
  working on. Anywhere else, the user would still read the wrong draft first, with a warning
  under it.
