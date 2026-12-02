# A text to an allowed person goes without a card

Amends `docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md`. Its 2026-11-03
amendment replaces the rule-based grant below with Allowed recipients and Send texts without asking.

Every text Atlas sent from the user's Messages waited on its card, whatever the user had said,
while an email or Slack message to the same person could go after Auto Review. Grok Bot's text
card offers "Always allow" for its recipient, and the developer chose the same on 2 Nov 2026: a
text card to one person offers **Always allow for this person**, which saves an Allow
automatically rule in the user's words ("Send texts to +15551234567 without a card", source
`draft_card`, listed and removable wherever Auto Review rules are). Once it is saved, a later text
to that person goes after Auto Review with no card (`sends_now.goes_now`, carried out by
`requested_work.execute`), when the floor clears it (`floor.send_clear`'s `imessage.send`
branch): one person, over iMessage, words alone, no link to a private file.

## Considered options

- **Keep every text on its card:** safest, but the user must press Send on every reply to the
  people they text all day, and email to those people already goes without one.
- **Let any rule cover texts, as a free sentence:** a group text, a file or an SMS conversation
  would ride on a rule the user wrote for one person; the floor keeps those on their card.

## Consequences

- A group, a text carrying a file, a conversation over SMS or RCS, someone not allowed, and a
  card from before texts named their service keep their card. Removing the rule brings the card
  back.
- So does an allowed person with no conversation yet: the Mac sends someone new over SMS when
  iMessage can't reach them. And so does a text the Mac matched to a conversation whose person
  isn't the one asked for (`asked_for`): two international numbers are one person only when every
  digit matches, so Mexico City's +52 55 1234 5678 is never New Jersey's +1 551 234 5678.
- A text is confirmed only by a row Messages wrote after the send began, in the conversation it
  went to: the same words sent earlier, or to someone else, never confirm it.
- Needs approval, a Subagent's or a round's work, and Auto Review's block still keep the card.
- Someone new must be named by a number in international form or an email before any card.
- A person is one handle however their number is written (`phone_numbers.handle`, Google's
  libphonenumber): `+1 415 555 0100`, `(415) 555-0100` and `4155550100` are all `+14155550100`,
  a number without its country read in the user's region, the country of their time zone, and
  only when it is a real number there (a US number written the US way by a user travelling in the
  UK is refused, not made a +44 number). The rule is saved in that form, and a rule saved in
  another form still matches.
