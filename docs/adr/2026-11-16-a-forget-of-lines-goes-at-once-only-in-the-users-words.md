# A forget of lines goes at once only in the user's own words

Status: accepted (2026-11-16). Amends the 2026-11-07 amendment of
`2026-10-29-auto-review-checks-actions-under-a-code-floor.md`.

A forget of lines alone went at once, with no card, whenever the user asked for a forget in their
chat and the model quoted that ask in `users_word`. Nothing tied the lines to the ask. On the live
model the user wrote "Forget everything about the security questionnaire", and the forget also
named `security review`, a different matter on Priya's and Helix's pages. Those lines left every
page and every past version, `security review` was kept as forgotten words so no reading writes it
again, and the reply named only the pages the user expected
(`.scratch/rolodex-audit-2026-11-16/issues/20-what-the-live-model-did-with-the-users-word.md`).
A Forget has no Undo (GLOSSARY.md, Forget), so the user lost words they never asked to lose and
was never told.

Now a forget of lines goes at once only when every word of each line is a word of the ask it
quotes (`rolodex_deletes.beyond_the_ask`). Any other forget waits on the user's card, as a forget
of whole pages does: the card lists every line of every page it would take, by the page's name,
and how many source notes hold them (`rolodex_forgets.takes`), and its Allow carries out exactly
that call. Either way the forget's answer says what it took, line by line and page by page, and
how many source notes (`rolodex_forgets.went`), so the model can tell the user. Code holds the
rule, as the floor holds a delete's card; the tool's description says it too, so the model can
quote the user's words and spare them the card.

The trade-off: "forget that Priya has a dog" with the line `dog named Rex` now waits on a card,
since the user never said "Rex". The model can forget `a dog`, which the user did say, at once,
and the answer then says it took "Has a dog named Rex." from Priya's page.

## Considered options

- **A line shares at least one word with the ask.** Rejected: `security review` shares
  "security" with "the security questionnaire", the very case that went wrong.
- **Say what went, and keep forgetting at once.** Rejected: the user hears of a lost line only
  after it is gone for good, with no Undo.
- **A card for every forget.** Rejected: a forget in the user's own words takes only what they
  named, which is the supported edit the 2026-11-07 amendment lets go at once.
