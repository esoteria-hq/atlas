# A forgotten person stays forgotten until the user brings them back

Forgetting a person took their page and every line about them out of the Rolodex and its
History, but the nightly reading lists everyone on the user's mail and meetings again, so the
next night it could make the same page from the same mail. Now forgetting a person page keeps a
mark (`rolodex_forgotten`): the names and handles the page had, and any line forgotten that is a
handle alone. Code that lists people for the reading (`rolodex_to_read`) leaves their addresses
out and names them beside no one else's meeting, the Touches code writes no line with them, and
the folder's one writer (`rolodex_pages.write`, which the page tools, a CRM link, leaving
someone out, carry-over and undo all go through) refuses without the user's word any person page
that would bring them back, so no source (mail, a chat, a CRM, an upload, a campaign) and no path
skips the check. A page brings them back when it holds one of their handles, or one of their
names and no handle a kept page (not a forgotten one) already holds: the same person reached at a
new handle, a Slack handle say, is still them.

The way back is the user's own word: a page written for them with `users_word`, the user's words
in a chat or Compose asking Atlas to keep a page on them, lifts the mark when it holds one of
their handles, or names them and holds no handle, and the reading lists them again from then. Asking about them is not enough: "who was Tom?" is a question, not a wish
to keep his page. Forget everything deletes the marks with the Rolodex.

Someone else of the same name is told apart by a handle: a page the Rolodex already keeps for
another person of that name stays theirs and is kept as any other, and a new page of that name at
a handle no kept page holds takes the user's word, since Atlas can't tell a namesake from the
forgotten person at a new address. That word writes the namesake's page and lifts nothing: the
forgotten person's handles stay forgotten.

An opt-out matters more than forgetting. When a forgotten person asks not to be written to (a
campaign reply, a provider's opt-out), or the user leaves them out, Atlas keeps a page of their
address alone: named by it, holding only it and Left out with why, so every send that checks a
page still finds them Left out. Nothing more joins that page and it lifts no mark; the reading
still leaves them out.

The same holds when the forget itself touches someone Left out. Forgetting their page keeps that
record with all the handles the page had; forgetting one handle of a Left out page keeps that
handle in its own record, and the page stays Left out by the rest. Before, such a forget was
refused ("Lift Left out first"), which made the user choose between forgetting and the opt-out.
Forget everything (`rep.forget`) keeps the same records for everyone Left out, with why and who
left them out, and tells the user how many it kept ("Atlas kept 2 people Left out by their address
alone, so it never writes to them."); the marks of who to forget go, so a later reading may add to
those records as to any page, but never lifts Left out without the user's word. A Left out page
with no handle keeps nothing: nothing reaches anyone through it, and its name was what the user
asked to forget.

The trade-off: to stay forgotten, the person's names and handles stay in the database beside the
envelopes, which were already kept; they leave no page, no line and no History but that Left out
record when they ask not to be written to.

This narrows `2026-10-24-code-lists-the-people-the-rolodex-reads.md`: the list is everyone on
the envelopes but those the user said to forget.

## Companies, lines and pages the user stops keeping (2026-10-26)

Only a forgotten person left a mark, so a forgotten company page, a forgotten line ("forget that
Priya is moving to Lisbon"), or a page the user said to stop keeping came back from the next
email, a chat or the memory review. Each now leaves the same mark, with a kind: a company page its
names and domains (checked as a person's names and handles are, against company pages only, so a
company forgets no person and a person forgets no company), a line that is no handle alone its
words, and a page the user's word deletes (`rolodex_write` with `users_word`, not a merge, which
deletes a page into another holding its handles or names) its names and handles or domains, as a
forget of it would, without rewriting History. `rolodex_pages.write` refuses without the user's
word any file (a page, a source note, a log.md heading, from any path) that would newly hold a
forgotten line, the same whole-words match the forget took them out with; the Touches leave out a
thread or meeting a forgotten line names; and the `memory` tool, the background memory review
included, refuses an entry holding a forgotten line, handle or domain, a forgotten company's
name, or a forgotten person's full name, unless a kept page goes by that name. In memory a person
is known by what tells them apart: a full name, an address, a handle. A first name or nickname
alone ("Sam") is too many people to refuse. The user's word lifts a mark as before: a write that
holds what was forgotten, undoing the deletion that stopped a page, or a memory entry the user
asked for in their chat or Compose (`users_word` on `memory`, checked as the Rolodex's writes
check it). Work the user didn't start (the memory review, a run begun on other people's text)
has no such word, even when it could quote the user's chat. Forget everything deletes every mark,
as before, and keeps who is Left out.

An opt-out is never refused for what was forgotten. Left out (who, where from, why) and a page
holding nothing but a name, handles and Left out are never searched for a forgotten line, and
leaving out a new address whose page would bring back a forgotten person by name keeps that
address alone, Left out, as a forgotten address does. Neither lifts a mark.

Code can't catch a forgotten line said in other words, and the reading isn't told what was
forgotten, since telling it would put the words back where the forget took them out. Forgetting
a line on What Atlas knows (memory's own Forget, with its Undo) is a separate thing and leaves
no mark.

## A name written another way, or taken later (2026-11-16)

A page came back in two writes: kept first at a new address under another name, then renamed to
the forgotten one, when its own address counted as a handle a kept page holds. "Tom A. Reed",
"Reed, Tom" and "Tom Reed (Northwind)" came back in one. Now a page goes by a forgotten name when
it holds all the words of a full name in any order, or the one word of a one-word name, and is a
kept page only when another kept page shares a handle with it, or it already went by that name
at a handle it keeps. A page that takes the name only now, a Left out record grown, takes the
user's word. The cost: a page named by an address that spells the name (tom.reed@example.com)
takes the user's word too, since Atlas can't tell that address from the forgotten person's new one.

## An undo lifts its own delete's mark, and no other (2026-11-16)

History's Undo of "You asked to remove Leo Grant" was refused: the delete had marked Leo, and
the undo's word ("Undo, from History") named no one, so the mark stood against the page the
user asked back. An undo now lifts the marks the deletes it puts back left
(`rolodex_forgotten.left_by`: a mark of just the names and handles a page it deleted had) and no
other, whatever the user's word names, in History or in a chat. No mark of just what a page names
can stand while it stands, and a forget takes the page out of History too, so such a mark is
that delete's. A forget is for good: a mark it left (the other Tom Reed the user forgot, say)
still refuses the page an undo puts back by that name, and nothing an undo does lifts it. The
user brings that person back by asking for a page in chat, as before.

Every refusal History's Undo meets reaches the app in words said to the user (`Refused.to_user`:
"You said to forget Tom Reed, so Atlas keeps no page on them until you ask for one in chat.");
before, the app showed the model's ("The user said to forget …: Write nothing about them.").

## A forgotten person named on another page (2026-11-16)

After the user deleted Leo Grant's page in their own words, the model rewrote Brightwater's page
naming him ("Its logistics contact, Leo Grant, …") and the folder's writer took it, since it
refused a forgotten person's name only on a page that goes by it. Memory already refused that
fact. Now `rolodex_pages.write` refuses without the user's word any file (a page, a source note,
a log.md heading, from any path) that would newly name a forgotten person as memory reads them
(`rolodex_forgotten.people_named`, `named_in`'s words: a full name or a handle, never a first name
alone), but a name a kept page goes by, or that the page being written goes by: a company named
like a forgotten person forgets no one, and a person page is judged by its name as before
(`brought_back`). A file that already named them keeps their name through later writes: deleting
a page takes nothing out of the others, and only a forget does. The user's word naming them
writes it and lifts nothing, since naming someone on a company's page is not asking for their
page. An undo of the delete that left the mark writes what it puts back, as it lifts that mark.

The cost: a source note of a thread the forgotten person is on says "a contact" where it would
have named them, and the model is told whom it may not name, as every refusal here tells it.

## Considered options

- **A note in RULES.md or log.md the model reads.** Rejected: the folder's History would hold the
  words the forget took out, and nothing would check the model followed it.
- **Delete their envelopes.** Rejected alone: the next mail brings them back, and the threads of
  others they are on stay.
- **Bring them back when the user asks about them.** Rejected: a question is no wish to keep a
  page, and Atlas would guess which question counts.
- **Check only in the page tools.** Rejected: code that writes pages itself (a CRM link for a
  campaign's contact, leaving someone out) skipped it and rebuilt the page.
- **Match by handle alone once a page has one.** Rejected: the same person at a new handle got a
  page again.
- **Keep an opt-out without any page.** Rejected: every send checks Left out on the pages, and a
  second place to check would be one a send could miss.
- **Refuse to forget someone Left out.** Rejected: the user could not forget them without first
  lifting the opt-out, the one thing that must stay.
- **Forget everything deletes who is Left out too.** Rejected: "everything" would let Atlas write
  again to people who asked it to stop.
- **A second list for companies and lines.** Rejected: one table and one check in the folder's one
  writer keep every path honest; a second list would be a second place a path could miss.
- **Mark every deleted page.** Rejected: a merge deletes a page into another, and Atlas's own
  tidying deletes without the user's word; only the user's word to stop keeping a page marks it.
  Undo is "put it back as it was", not "never again", so it marks nothing.
- **An undo lifts every mark its page would bring back.** Rejected: a forget is for good, and an
  undo of a delete is not the user asking again for what they forgot.
- **Refuse a forgotten person's name only on a page that goes by it.** Rejected (2026-11-16):
  the model put a deleted person back on their company's page in its own words, which memory
  refuses; the Rolodex kept less of the user's word than memory did.
- **Match the delete's mark by the commit that made it.** Rejected for now: it needs a column on
  every mark, and a mark of exactly what a deleted page named is already only that delete's.
