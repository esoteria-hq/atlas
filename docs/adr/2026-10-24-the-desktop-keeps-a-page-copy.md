# The desktop keeps a page copy, and reads pages ahead

Every page of the main window used to ask the engine for its data only once it was opened, and
the window forgot what it read five minutes after a page closed and whenever it quit. Every first
visit drew grey loading lines for a round trip to the server (about 0.22 s from the user's Mac to
`atlas.esoteria.ai`) plus whatever the engine was busy with first. Now the desktop keeps a page
copy: what each page last showed, in the app's IndexedDB on the user's computer, written as each
page read changes (`desktop/src/renderer/api/page-copy.ts`). The next window opens every page with
it at once and reads it again quietly behind it, the way Linear and Superhuman open from what
they hold. The window also reads every page's first reads ahead, one at a time while it is idle
once Atlas answers, and a page's (or a person's) as the pointer comes over its way in
(`desktop/src/renderer/app/page-reads.ts`).

The copy holds the user's people, cards, meetings and documents on their computer's disk, so it
is bounded: only reads a page marks `kept` are copied (never an email thread, a file's bytes or a
Find's answers); a copy belongs to one sign-in and one version of the app (a digest of the server
and key, never the key itself), and any other is dropped unread; it lasts a week; and Sign out,
or the server refusing this computer's sign-in, deletes it. The engine's data is never touched by
it. The website keeps none, since a browser may be shared and its key is a cookie the page can't
read to tell one sign-in's copy from another's
(`docs/adr/2026-10-17-the-website-keeps-its-key-in-a-cookie.md`).

Chats are in the copy too (2 Nov 2026): each chat's newest page (`api/chat-pages.ts`) is a kept
read, so a chat the user read before opens at once in the next window, and the window reads the
ten newest chats ahead while idle, as Grok Bot reads every chat's newest messages at launch. A
chat holds what the user and Atlas said, which may quote an email, so it belongs to the same
sign-in and build, the same week and the same Sign out as every other read; deleting a chat
deletes its copy at once. Only the 20 chats read last keep their page (`KEPT_CHAT_PAGES`); an older
one lets go, here and in the copy, so the copy doesn't grow with every chat ever opened.

A copy outlives an app update (7 Nov 2026). It belonged to one version of the app, so every
update threw every page's copy away: the update to 0.1.5 drew every page's grey lines again. A
copy now belongs to the shape of what it holds, `__COPY_SHAPE__`, a digest of the wire contract
(`src/contract/generated.ts`) and the renderer's reads (`src/renderer/api/`) made at build time
(`desktop/renderer-react.ts`). An update that leaves those files as they were keeps the copy; one
that changes them drops it unread, as before, so a page never draws data an older shape wrote. Grok
Bot keeps its on-device slices the same way, each dropped only when its own `schemaVersion` changes
(grok-re `static/extracted/dist/renderer/assets/index.eager-app-BPR02W4s.js`, `gfn` and `vfn`).
Settings › Vault's reads (the user's saved logins and details, their command secrets by name) are
read ahead into the window and never kept, since the Vault keeps them sealed on the server
(`desktop/src/renderer/api/vault-reads.ts`).

Each read in the copy has its own shape (25 Nov 2026, ESO-484). `__COPY_SHAPE__` changed at every
release: each one changed the wire contract, so every update still dropped the whole copy and every
page drew its loading lines again (measured: after a simulated update, the Rolodex blank or grey for
648 ms after its click against a far engine, Home for 831 ms). The copy now belongs to the sign-in
alone, and each read carries the shape it was written in: a digest of the type its read returns,
every field down to the bottom, under the fixed words its key starts with
(`desktop/src/renderer/api/copy-shapes.json`, made by `desktop/scripts/copy-shapes.ts` with
TypeScript's own checker over every kept read; desktop-static fails while the file isn't current).
A read is restored only while this app's shape for it is the one it was written in, and a read the
file doesn't know is never written. Run over the releases, 0.1.7 to 0.1.8 would have kept 33 of its
44 reads and 0.1.8 to today's main 38 of 43, where before it kept none. Considered and left: one
digest of only the types kept reads return (still changed every release, as `executions` and
`connectors` do), a version bumped by hand (forgotten bumps draw an old shape), and drawing an old
copy anyway because each read is read again (a page could draw a wrong field, or throw, before the
read lands).

A page never draws a failure it isn't in (25 Nov 2026, ESO-484). Against a far engine the Calendar
opened on "Atlas can't reach your calendar right now" for 0.3 s at every launch, and Home sometimes
on "Atlas couldn't read today's work", over a copy that held both (run `2026-11-25-14-22-47-35`).
Two reads failed that were never sent: the engine names its followed pages as the socket opens,
and reading the restored month again, with no page asking for it yet, had no read to read it by;
and a page's first reads, asked while the window's socket was still opening, were refused at once.
Now a naming reads again only what a page has asked for, and a request made on a start's first try
at its socket waits for it. What was asked on a page and what Atlas suggested for it are kept too:
a page's earlier asks drew "Opening what you asked here before…" first, and its Say line came 1.2 s
after the page. They hold what the user asked and Atlas said, as a chat does, so they belong to the
same sign-in, week and Sign out.

The copy keeps what Atlas keeps (26 Nov 2026, ESO-484). A card decided within a second of a
relaunch came back as waiting for a third of a second, since the shorter list was written a second
on, after the window closed; a decided card now leaves the copy at once. An ask whose task failed
was drawn from the copy at the next launch and gone at the one after, since Atlas keeps no record
of it; a page's asks are now read again from Atlas once an answer lands, never added here. Needs
you's Set aside, a person's reminders, an opened card's work and questions, and a chat's tasks (its
question card, the rail's "waits on you") are kept; a card's email
thread and the email itself stay out of the copy, as every email does, and are read as the
pointer comes to Show instead. An answered question leaves the chat's tasks and the rail's marks
at once, in the window and the copy, and both are read again then: it came back for a third of a
second at a relaunch within a second of the answer, and the rail said "waits on you" until its 3 s
timer (run `2026-11-26-06-52-09-35`). A chat's answered questions are kept, so the settled line
opens with the chat rather than 0.35 s after it. A meeting's page is kept too, and read again on
every visit: it said "Reading your calendar." for one round trip after every relaunch. A chat
deleted or renamed here is in the copy's chat list at once too (27 Nov 2026, ESO-583): a window
closed within a second of a delete opened the rail on grey bars, since the delete took the list
out of the copy and wrote the shorter one a second on, and a rename drew the old name for a round
trip (run `2026-11-27-18-06-32-35`). A deleted chat's tasks and answered questions leave the copy
with its page, as its page always did.

A Forget empties the copy (13 Nov 2026). After Forget everywhere or Forget everything the engine
held none of the words, but the copy did: a kept read no open page read again kept them as a
record, and IndexedDB keeps a cleared or overwritten record in its files until it next compacts,
which for a copy this small may be never (run `2026-11-13-09-44-24-20`: 16 lines of the two
wordings in the database's log after Forget everywhere, none in a record). Deleting the database
left them too, in the table its flush wrote. Now, once the engine answers that it forgot, the
window empties the copy and goes on copying, and emptying it, at sign-out too, has main delete
IndexedDB's files through Chromium's own clear (`session.clearStorageData`,
`desktop/src/main/page-copy-files.ts`), which holds only the copy.

## Considered Options

- **A sync engine holding all the user's data on the computer, as Linear does**: pages would read
  only locally, but most of Atlas's data is written by Atlas on the server, so it would mean a
  second store and a sync protocol for much the same feel.
- **Only reading pages ahead, with nothing kept on disk**: no user data on the computer, but every
  launch would draw grey lines again until the reads ahead land.
- **localStorage for the copy**: synchronous, so writing a large Rolodex would hold the window,
  as Slack found; IndexedDB writes off the window's thread and keeps dates and bytes.
