# Open items are records, read one at a time

Status: accepted (2026-11-11).

Each Open item is its own record with its own version, as Grok Bot keeps each tracked task
(`~/code/grok-re/static/sand-host/x-00b0aa1/sand-host/host-main.cjs:780938`; an update carries the
task's version, a conflict is per task, `host-main.cjs:27141`, `:27213`). `UpdateOpenItems` read
with no id lists the open items one line each (id, heading, whose move, deadline, next check, last change),
as Grok Bot lists its tasks (`sand-eval-runner.cjs:630770`); read with an id gives that item's
block and version. A write carries the item's version, not the whole list's, and is refused only
when that same item changed since, with its version and block as they are now; a write returns
the new version. A write is the item's whole block or one snippet of it (`old_string`,
`new_string`, `sand-eval-runner.cjs:630651`).

An item keeps notes: after its lines, a short current summary Atlas rewrites so reading the item
alone is enough to carry on, never a progress log (`host-main.cjs:780947`, `:780950`). A heading
holds at most 120 characters (Grok Bot's name, `sand-eval-runner.cjs:449169`) and a Next check's
reason 300; a block written without notes leaves the item with none, and the write gives back the
notes it left off. `remove_sources` takes a source off, also for a run that source started; a
source deleted from the Sources line stays, and the write says so. An item keeps 30 sources: its
first, the one it was founded on, and the newest after it, a 31st pushing out the oldest after
the first, named in the write's result. Every limit a
write is held to is in the tool's description. Code's lines (Live card, Decisions asked, Already
told) are passed over on a write instead of refused. A migration moves every heading longer than
120 characters into the item's notes and cuts the heading.

Why: live over five days (Nov 5 to 10), `UpdateOpenItems` failed on 48% of 1,227 calls on one
profile, 42% of 1,222 on another and 29% of 151 on a third. The version covered all of
OPEN_ITEMS.md, so another run's change, or a card's expiry line, broke a write (108, 281 and 25
refusals). An item that reached 30 sources could never be written again (108 refusals). With
nowhere to keep what it knew, the model wrote its progress into the heading and the Next check's
reason, past limits the description didn't state (about 400 refusals), and reading the whole file
cost about 84,000 characters a read on the largest profile.

OPEN_ITEMS.md and CLOSED_ITEMS.md stay on disk, rendered from the `open_items` table after every
change and once after a migration, as the developer's view of every block; no engine code reads
them. Amends
`2026-11-01-open-items-are-two-markdown-files.md` (Atlas no longer reads the file whole) and
`2026-11-03-open-items-are-written-only-as-blocks.md` (a write carries its item's version, and a
source can be taken off).

## Considered options

- **Keep the whole-file version and retry on a conflict in code.** Rejected: a retry rewrites a
  block the model never saw in its new state, and reading stays the whole file.
- **Notes left out of a block keep what the item has.** Rejected: a block is the whole item, as
  Grok Bot's document is; a write always follows a read or a write that returned the block, so the
  notes are in front of the model when it writes.
- **Refuse a 31st source and ask for one to be taken off.** Rejected: the source code adds for
  the run's own news would block every write of a repeating problem's item until the model removed
  one; the oldest source of a repeating problem is the one that stopped mattering.
