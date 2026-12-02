# Open items are written only as blocks

Status: accepted (2026-11-03). Amended by
`docs/adr/2026-11-11-open-items-are-records-read-one-at-a-time.md`: a write carries its own
item's version, not the whole file's, may be one snippet of the block, and `remove_sources` takes
a source off.

Every change to an Open item goes through its block in OPEN_ITEMS.md: `UpdateOpenItems` takes
read, write (the item's whole block, with the version the last read gave), close, search_closed
and withdraw_card. The store's row actions that change an item (add, edit, advance, reopen,
resolve) are what write and close become inside the code, and a call naming one is refused,
whether it comes straight to the tool or through the tool catalog. Its two reads (get, search),
which change nothing, are still answered for a call an older conversation made, but never offered.

A block may carry a `Sources:` line naming what the item is about: an email thread the
conversation read, by the thread_id ReadEmailThread gave (code fills in the account it was read
from, and refuses an id no tool result gave), or a source as the file shows it
(`kind · account · id`). A rewrite never takes a source off. A new item's identity is its
heading's words and every source it has, named or the one its run was started by, so writing the
same thing about the same sources again lands on the item, or on the one it closed as when the
news is stale, instead of making a second one.

Why: the block's checks (all seven lines, read before write) held only for write; the old row
actions saved an item without them. Closing them showed what only they could do: name the thread
an item is about, give it an identity that found it again, and so keep stale news from bringing a
closed item back. The Sources line and the identity from heading and sources bring those to the
one checked path.

## Considered options

- **Hide the old actions from the model and keep accepting them.** Rejected: two ways in, and
  the one without the checks stays reachable.
- **Let Atlas write a source in full (kind, account id, thread id).** Rejected as the only way:
  a read shows Atlas the thread id and the address, not the account's id, and a source is
  verified from what the run read, never taken from the model alone.
- **Refuse a new item that shares a source with an open one.** Rejected: one email can hold two
  obligations; the heading tells them apart.
