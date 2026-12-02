# A deleted page takes the source notes only it cites

Status: accepted (2026-11-16).

Deleting a person on their card took their page and left its source notes under `raw/`: the
email or meeting each came from, the person's name and the exact words a page relied on. Nothing
read those notes again, since no page cited them, and nothing asked the model to delete them. The
Rolodex audit of 2026-11-16 saw it while driving
(`.scratch/rolodex-audit-2026-11-16/issues/05-what-a-forget-leaves-behind.md`).

RULES.md keeps a source note for each item "a page relies on", never a copy of the item. A note no
page cites relies on nothing, and the user asked for the person's page to go, so their words
should go with it. A forget already takes every source note holding what it forgets
(`docs/adr/2026-10-31-forget-purges-everywhere-and-keeps-a-marker.md`); a delete is not a forget,
so it stays in History and one undo puts it back.

Now a write that deletes a page for good (no merge, `rolodex_deletes.unmerged`) also deletes, in
the same change, every source note that page cites and no page kept or written in that change
cites (`rolodex_deletes.with_its_notes`). The delete's card says so ("Deletes: Raj Mehta and 1
source note"), so nothing goes that the user wasn't shown, and one undo puts the page and its
notes back together. A merge keeps every note: the page it goes into takes its words in.

## Considered options

- **Refuse the delete until the model deletes the notes itself, as a tied page must be
  rewritten.** Rejected: the notes are found by code exactly, and the model would only repeat
  what code already knows, one more call per delete.
- **Leave the notes for the reading's lint.** Rejected: lint looks for pages nothing links to,
  never for notes, and the person's words would stay until then.
