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

## Considered Options

- A separate model call per card after it is made, as old Atlas's face sweep: more uniform, but a
  model call per card, a heading that lands after the card shows, and a writer that never saw the
  chat. Rejected.
- Headings only from the card's fields: never wrong, but never says why. Kept as the fallback.
