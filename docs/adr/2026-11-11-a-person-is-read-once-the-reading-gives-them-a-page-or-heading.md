# A person is read once the reading gives them a page or heading

Narrows `2026-10-24-code-lists-the-people-the-rolodex-reads.md` in two places.

A person handed to a Rolodex reading is ticked off once the reading gives them a page or a
`not kept` (or `own`) heading, however many of the threads handed for them it read; the threads
it read are kept only as a record of how far it got. A heading names the person by their address,
bare or after their name (`Priya Shah <priya@x.com>: why`). A person given neither is tried again,
three times at most, as before.

The list leaves out someone only ever on mail a third party sent: an invitation's other guests, a
machine's list of recipients, a colleague copied on someone else's mail. RULES.md gives a page
only to someone writing to the user as themselves, written to by the user or in a meeting with
the user, so the reading could only give them a heading. Someone who met the user stays on the
list and can earn a page: a salesperson needs the champion's boss who only joins the calls.

Mail Gmail files under its Updates, Social and Forums tabs is kept with the envelopes, marked, and
lists its sender only once the user wrote to them (before or after it came). A prospect's inquiry
sent through their company's CRM lands in Updates, tabs on or off, so leaving the tabs out would
lose people the user deals with; a payment service's receipt or a forum's reply, from someone the
user never wrote to, hands the reading no one.

On 2026-11-08 the first fill of one live profile gave up on 234 of its 523 people. 226 of them had
a `not kept` heading written as `Name <address>: why`, which settling read as the address and
never matched; a person with a page written from part of their mail would also have been tried
again. Of 2,248 threads read, 1,964 belonged to people then not kept, 327 of whom were an
invitation's guests.

## Considered options

- **Tell the model to write the bare address.** Rejected: the heading the model chose still says
  the address, and every reading would have to remember the rule.
- **Keep "every thread read" for `not kept`.** Rejected: reading a newsletter's every issue to
  decide nobody belongs is the cost the live profile paid; the heading is the reading's judgment.
- **Leave Gmail's Updates, Social and Forums tabs out of the envelopes.** Rejected: a person's
  mail sent by a tool of theirs lands there, and the reading would never be handed it.
- **A recipient count above which an email's people are left out.** Rejected: a number decides
  nothing about whether someone writes to the user, which is what RULES.md asks.
