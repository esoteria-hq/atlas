# Forget purges everywhere and keeps a marker; Remove is the undoable one

What Atlas knows had one action, Forget, and it only took a line out of its file. The memory log
kept the words, and so did the daily file, Archived memory, the Rolodex and the Rolodex notes, and
the next memory upkeep could learn the line again from the same chat. There are now two actions.

**Remove** takes a line out of its file. The memory log keeps the change (stored with the source
`forgotten`, its name from before), and Undo puts the line back exactly as it was: same place,
same words, same evidence. This is the old Forget.

**Forget** (`memory.forget`, `atlas/api/memory_forget.py`) takes the words out of every store that
holds them. That covers USER.md, MEMORY.md, Archived memory, the daily files (Heard, not yet kept,
and the "you said" lines waiting for the upkeep are among them), the memory log, the Rolodex's
pages and their History, and the Rolodex notes. It takes out the line itself, every earlier
wording the memory log says it had (what each edit, Undo or move overwrote; amended 2026-11-13,
when an edited line's first wording was found left in the log and What Atlas did), and every
line on its topic. The memory log's records about it keep only that something was forgotten:
their id, time and file, as `forget` records. Forget keeps one thing, a **"don't relearn" marker**. The
marker is the topic as a short label, the line's telling words, at most four, in the line's order
("Priya moving Lisbon May", `atlas/forgotten_topics.py`). The user sees it on What Atlas knows
and can remove it. A text is on the topic when it holds most of the label's words. A label of
one word ("Rowan", from "Name: Rowan") is only a text that says nothing else, so forgetting the
user's name doesn't take every line that mentions them.

The marker is a `topic` mark in `rolodex_forgotten`, the table that already keeps forgotten
people, companies and lines out (`2026-10-25-a-forgotten-person-stays-forgotten.md`). Every check
that reads that table now refuses the topic too: the `memory` tool, the memory upkeep (which is
also shown the markers in its model call), the Rolodex's one writer and its Touches. The user's
own word (`users_word`) still keeps a line and lifts the mark, as it does for a forgotten person.
Removing the marker on What Atlas knows lifts it as well.

The order makes a Forget hold against a save already under way. The marker is kept first. The
purge runs under the lock every memory writer takes. The upkeep checks the markers again as it
applies each learning, and inside that lock for a line it writes to USER.md or MEMORY.md. So a
save either runs before the purge and is purged, or runs after the marker and is refused.

A chat whose frozen prompt still holds a forgotten line is told, in the next Task note it writes,
that the user had Atlas forget what it knew about the topic and not to use it. The note names the label, never the words. Forget then reads every store again and
answers with those still holding the words. The page says "forgotten" only when that list is
empty.

The memory log now keeps every change. It used to keep only its newest 1,000 records once it
passed 1 MB, so "every change is undoable" wasn't true. Forget, which rewrites the log, and Forget
everything, which deletes it, are the only ways it shrinks.

**Amended 2026-11-13: a forgotten line is gone in every wording.** Two gaps were left. The marker
kept only the current wording's topic, so after "Lives in Pune." was edited to "Lives in Mumbai."
and forgotten, the upkeep could learn "Lives in Pune." back from an old chat. And Forget
followed the log only back from the wording it was given, so forgetting "Lives in Pune." from
Recently learned left "Lives in Mumbai." everywhere. Forget now follows the memory log both ways,
to what each wording overwrote and to what it became, until no new wording turns up
(`atlas/memory/forget.py`, `of_line`), so starting from any wording finds the same set. Every
wording's topic is purged and checked like the first one's. Forget reads the log for those
wordings before it keeps the marker, then keeps the marker before the purge, as above. One Forget
keeps one marker holding every wording's topic, the forgotten wording's first (`names` of its
`topic` row in `rolodex_forgotten`; `keep_marker`). Forgetting the same line again, from any of
its wordings, finds that marker by its first topic and adds any topic it lacks. Every check
refuses a text on any of a marker's topics. Don't relearn lists the marker once with all its
topics ("Lives Mumbai, Lives Pune"), and Remove lifts them together. `memory.markers` sends
`topics` beside `topic`, which stays the first topic for older desktops. The desktop and the
engine ship separately, so a new desktop reads a marker with no `topics` (an older engine's) as
its one `topic`.

## Considered options

- **Keep the forgotten words in the marker.** Rejected: the words would then stay in a store,
  which is what Forget promises they don't.
- **Ask the model for the topic's label.** Rejected: Forget is a click, it must work offline from
  the model, and the label has to be the same words the checks match on.
- **One marker per wording** (2026-11-13). Rejected: Don't relearn would list one Forget several
  times, and removing one entry would let Atlas relearn the line in its other wordings while the
  user believes the Forget still holds. One row holding several topics needed no schema change,
  since a mark's `names` is already a list.
- **A separate table for markers.** Rejected: the forgotten-person mark already reaches every
  writer that could bring a forgotten thing back. A second list would need each writer to read
  both.
- **Purge the sessions' messages and frozen prompts too.** Not done: they are the user's chats,
  which they delete themselves. The marker keeps the upkeep from learning the line from them
  again, and the Task note keeps a running chat from using it.

Amended 2026-11-16, after an audit of memory found Forget taking too much and leaving some behind:

- A text is on a marker's topic only when it holds most of its words each as a word of its own, in
  one of its forms ("moved" for "moving", "Priya's" for "Priya"): "Daniel" no longer holds "Dan",
  and one "Salesforce" no longer counts for both "sales" and "Salesforce". Only a card field's or a
  How you sell label is set aside before the topic is read, so "at 9:30 on Fridays" is not the topic
  "30 Fridays".
- The line's other wordings are found through the memory log by its exact words alone; a line
  that only once read like it keeps what it became.
- Forget also takes the words out of where another learning came from (an email's subject, a
  window's title) and out of the copies kept of the memory files (`<file>.bak.<time>`), and a
  Forget run again takes every topic its marker kept, so one a store stopped halfway is finished.
- A line the user types, corrects or keeps on What Atlas knows on a marker's topic is their own
  word: it is kept and lifts the marker, as their word in a chat does.

Amended 2026-11-16, Remove: the memory upkeep no longer learns a Removed line again from the same
chat. A learning whose line is one the user took out with Remove and hasn't put back, or is on
that line's topic as a marker reads one, is left out with nothing of it kept when its words were
said before the Remove (`atlas.memory.upkeep.taken_out`, the memory log's Remove against when the
words were said). Remove still keeps no marker: what the user says after it is their word and is
learned as usual, and Undo lets the upkeep change the line again.

**Amended 2026-11-16: a running chat no longer reads a forgotten line.** The "[Forgotten: …]"
notice left the words where the model still read them: in the session's frozen prompt and in the
copies of changed memory its Task notes carried. Forget now takes the line out of every stored
Task note's copy (the rest of the note stays) and builds again, from memory as it is now, the
frozen prompt of each session that held it, as a compaction builds one
(`atlas/harness/conversation_notes.py`, `forget_shown`). A turn going at that moment finishes on
the prompt it began with and gets the notice; the next turn reads the new prompt. `memory.forget`
names "open chats" in `still_in` when a prompt still holds the line after, which happens only
when the store it came from couldn't be rewritten. The sessions' own messages, what the user
typed and what Atlas replied, still stay, as "Purge the sessions' messages" above decides; only
the frozen prompts are no longer left alone.
