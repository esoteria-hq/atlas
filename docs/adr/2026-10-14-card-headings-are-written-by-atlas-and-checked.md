# Card headings are written by Atlas and checked by code

An approval card leads with one line of what it does and why it matters to the rep ("Reply to
Priya to lock in the $30k pilot"), not its kind and account ("Email · dana@northwind.io"), which
said nothing to a rep with one account and read as a second address beside the recipient. A line
built from the card's fields can only say *what* ("Reply to Priya Shah"); the *why* is in the chat
the card came from, so the model that drafts the card writes the heading in the same call (a
`heading` input the registry adds to every tool that makes a card, and keeps with the card rather
than handing it to the tool), as old Atlas's card face was model-written. Code checks it before it
is kept (`atlas/store/card_headings.py`): it tidies marks, dashes and length, and refuses a
heading with an address, link or id, Atlas as its subject, a machine word, or a dollar figure
written nowhere in the card or its chat, since an invented number on the card the rep approves is
the one lie it can't carry. A refused or missing heading falls back to the line from the fields
(`atlas/api/plain_headings.py`), so no card is headless. The account it acts in shows under the
heading only when the rep has more than one it could act in.

A dollar figure is written in what the card came from only where that source writes it as
money: with $ or USD, a k/m/b scale or grouping commas, after a money label or price word
("Budget:", "the quote is", "paying"), before a money word ("48000 ARR"), or in a sheet's money
column or row. A bare number never vouches, because mail, chats and tool results are full of ZIP
codes, phone, order and ticket numbers, years and counts, and the model took them for a deal's
worth. Nor does a count's number, even grouped or scaled ("Seats: 48,000", a sheet's headcount
column). A money label that names a count after a linking word is still money, grouped or not
("Price for 10 users: 12000", "Revenue last 30 days:"), while "Total users:" counts. Nor does a
number in another currency: its sign or ISO code right beside it ("€48,000", "EUR 48,000",
"48,000.00 CZK"), the code alone in brackets in its label ("Amount (EUR):"), joined to a money
word in a key or header (`amount_eur`, "Revenue EUR"), or a record priced in one (HubSpot's
`deal_currency_code`, Xero's `CurrencyCode`, QuickBooks' `CurrencyRef`). A code elsewhere on the
line ("AMD renewal: $48,000") never blocks a figure. Capitals glued to a `$` mean another dollar
only when they are a country's own prefix (CA$, NZ$, HK$), so "AMOUNT DUE$48,000" is dollars.
Tool results are read as their fields, a JSON key being its value's label, including
pretty-printed and cut answers, Notion's typed properties, one-word CRM fields such as
`estimatedvalue`, and the cents Stripe, Chargebee and Square write. A `total` beside `results`,
`data` or `records` counts them, as a search's result count does, unless the record names its
currency; beside items or line items it is the amount. The trade is a real amount written with no sign of money
("closed Globex for 36000") refused; the model then leaves the figure out or names it as the
source wrote it. The same rule checks the words of Atlas's own cards, questions and briefs. A
heading goes on each card of a call whose own words and chat write its figures, and a source the
check can't read refuses the figure rather than failing the call.

## Considered Options

- A separate model call per card after it is made, as old Atlas's face sweep: more uniform, but a
  model call per card, a heading that lands after the card shows, and a writer that never saw the
  chat. Rejected.
- Headings only from the card's fields: never wrong, but never says why. Kept as the fallback.
