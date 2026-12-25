# The engine tells the desktop what changed, and a followed page isn't asked again

Every page of the main window asked the engine for its data again each time it opened, if its
last read was more than five seconds old, and the busiest pages asked on a timer as well: Needs
you's cards every second and Documents every five. The page copy
(`docs/adr/2026-10-24-the-desktop-keeps-a-page-copy.md`) drew the old data at once, but every
switch still sent a read to a server about 0.22 s away and drew again when it came back, and
every open window kept the engine reading the same cards once a second whether anything had
changed or not. T3 Code feels instant for the opposite reason: its server sends each client the
changes as they happen, and the client draws from what it holds.

Now the engine says what changed. Its page-change step (`atlas/api/page_changes.py`, a step of each
pass) already looked once a second at the rows Routines and the connections rest on; it now also
looks at what Needs you's cards and Documents show, read exactly as `execution.list` and
`document.list` answer, so a card fading at the end of its day counts as a change, not only a
row written. When any of them moved since its last look it sends one profile event,
`pages.changed`, naming the pages. Connectors (`connector.list` and `connection.list`) and the
month's money (`financial.summary`, `worth.tally`) followed on 10 Nov 2026, compared the same way:
the connections' older rows-only watch missed what Connectors shows from elsewhere (a sign-in's
problem kept in memory, the key file), so it could only make an open page read again, never let the
desktop stop asking; `connections.changed` still goes out for older desktops. It looks only while a
client is connected, so an engine nobody has open reads nothing; the reads it makes are the ones the
windows used to make, once for all of them instead of once per window.

The rest followed on 11 Nov 2026:

- **Routines**, once its answer was light (a finished run's words listed only as far as its row
  shows them, the rest read with `routine.run_words` when the row opens) and building it no longer
  wrote: the read starts a routine's memory only when it isn't there yet, and the look builds the
  answer without it. `routines.changed` still goes out for older desktops.
- **The Rolodex**, compared by everything its page list shows (the folder's newest commit, which
  every page or deal change moves, and the first fill's progress), since building the list takes a
  third of a second. `rolodex.changed` stays for older desktops and for a whole page.
- **What Atlas did and Home's results**, compared as `trail.list` answers them (the newest page and
  every page of the unseen results, as Home reads them all, one merge) every 10 s; a look marks
  nothing seen or shown.
- **The calendar**, read live from Google or Microsoft, so looked at every 30 s (the desktop's old
  timer) and only while a client is connected, over this month as seen from any time zone; the
  desktop follows only windows inside its month and keeps its timer for others. So the engine now
  reads the provider, and saves the meetings it answers as every calendar read does, every 30 s
  for as long as any client is connected, where before the desktop read it only while Home or
  Calendar was on screen. A provider that fails is part of what the page shows (its problem line),
  so it is compared like the meetings; one that doesn't answer within 10 s leaves the look unread.

The chat list (`chats`, compared as `session.list` answers it) followed on 16 Nov 2026, looked at
every 3 s, as often as the desktop reads the chats' marks: a chat Atlas wrote in by itself (a
Comeback, a card's wake, a job's news) moves up in it though no mark changed, and the rail used to
read the list again only when a mark changed or while one read working, so a short turn between
two reads of the marks left the chat in its old place until a reload. The desktop's chat list
(`desktop/src/renderer/store/sessions.ts`) reads again when the engine names `chats`, and keeps
its other reads as before. A look takes about 28 ms on a profile of 300 chats of 400 messages
each, most of it each listed chat's first message and last reply, which is why it isn't looked
at every second.

A watched page may have its own cadence, and a look that can't read a page (the database not
opening, a provider not answering in time) keeps the last answer, and its next readable look is
told as a change, since a client may have read the page failing meanwhile. The page-change loop
(`atlas/api/page_changes.py`) runs apart from the pass loop, each cadence's pages on a loop of
their own, one look at a time: as a step of each pass until 11 Nov 2026, a calendar read with no
end held card delivery, resumes, the heartbeat and every other page's look behind it. It reads
what the database alone answers on a thread of its own, through a read-only connection opened for
each look, so a look never holds the event loop (on a busy profile the cards took 2.9 s each
second, most of it looking up names by parsing every Rolodex page, now one join on its index);
only what the engine's live services answer (the connections, the calendar) stay on the loop. A
look writes nothing to the database off the loop (its connection is `query_only`, and a test reads
every such page so on a busy profile): set-aside cards are woken by each pass, and written briefs
are published on the loop just before Documents is read. The one thing it may write there is the
Rolodex's index, a copy of the folder's pages that any read brings up to the folder's newest commit
under the folder's lock; it never starts the folder, which every read leaves alone until it exists.
The first look starts as the engine does, which doesn't wait for it (a database that won't open
for it no longer stops the engine starting).

As each socket opens, the engine first sends `pages.changed` naming every page it follows, once
its first look at the pages it looks at as it starts is done: a socket open sooner hears it then,
so no client reads a page before the look its changes are told from. The
desktop (`desktop/src/renderer/api/followed-pages.ts`) takes a page named there as followed for
that connection: its reads are read once more, and from then on only when the engine names the page
again, never on a timer and never because the page opened (`staleTime` Infinity). A connection that
drops follows nothing until the next socket's first word, which makes every followed page read once
after a reconnect, so nothing missed while offline is kept. An engine from before `pages.changed`
never names a page, and the desktop keeps every timer and the five seconds as before, so the
desktop and the engine still ship in either order.

Considered: sending the new answers themselves rather than the page names (T3 Code sends its
state). It saves one round trip after a change, but the engine would have to read every followed
answer for every client and know each client's parameters; naming the page keeps one read per
change, made by the windows that hold it. Considered: rows-only fingerprints for the cards, as for
the routines. A card leaves Home when its day ends with no row changing, so the cards are compared
as answered. Considered for the cards: a fingerprint gate before building the answer. The
database changes nearly all the time on a live engine, and clock-driven fades would need their own
boundaries, so it would rarely save a read. Not followed yet: a whole Rolodex page, source notes,
History, Finds, Other ways in and the mailbox (`rep.get`). Each keeps its timer and its five seconds
until it is watched as it answers.

On 28 Nov 2026 the looks stopped reading every second whatever it cost (ESO-601). With a desktop
connected, the two busiest profiles on the server (2.6 GB and 1.8 GB) spent half of every second
building the cards on the look's thread, which held Python's lock against the event loop: those
engines ran at 50-100% CPU, and their calls to Google missed their deadlines (calendar looks timed
out every 30 s, Gmail's push notices went unchecked). A page the database answers now rests after
each read nine times as long as the read took, however often the database changes, so it takes at
most a tenth of the engine's time: a busy profile's cards, about 0.4 s a read, show a change within
about 4 s instead of 1 s, and a small profile's still every second. The gate considered above came
too, under the rest: a page is read again only once the database (SQLite's `data_version`) or the
Rolodex's folder changed, or a minute passed on the engine's clock for what the time of day alone
changes. It saves every read while nothing happens, as overnight; while runs write, the rest is
what holds. The cloud computer's cost checkpoint, which rewrote itself on every pass though its
seconds hadn't moved, writes only when they do.

On 25 Dec 2026 the gate itself stopped growing with finished work. Telling whether a commit touched
a page meant reading every card, approval and routine run, and every step of their tasks, again
after each commit: about 0.6 s of a core each second on a profile of 10,000 finished runs, for a chat
turn no page shows. The nine tables behind those reads now count their own changes, by triggers in
the write's own transaction (`page_table_changes`), and a stamp reads them again only once a count
moved. A task or step counts only when it belongs to a card, an answer to one, a routine's run or
another task, so a chat's own turn moves nothing. Considered: counting in the engine as its
connections commit. It costs a write nothing, but it can't tell a commit by another process
(`atlas worker`, the CLI) made in the same second as one of its own, which would leave a page
stale. A table rebuilt without its triggers is read after every commit, as before, and
`tests/api/test_page_stamps.py` fails.
