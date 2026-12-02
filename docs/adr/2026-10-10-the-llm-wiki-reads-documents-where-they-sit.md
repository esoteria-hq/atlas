# The LLM wiki reads the rep's documents where they sit

The LLM wiki is built from the documents in the rep's Desktop, Documents, Downloads and iCloud
Drive, and they stay on the Mac. The Mac lists what is there and what changed, with each file's
size, date and fingerprint; the server keeps that list, never the files. To read, the server asks
the Mac over the line it already opens (`docs/adr/2026-10-10-the-server-asks-the-reps-mac-over-a-line-the-mac-opens.md`)
for one group at a time, at most 100 MB, reads each file once and deletes it, then asks for the
next. A page keeps what Atlas learned and which file said it.

Old Atlas mirrored the same folders to the server and compiled every file (its ADR-112, "mirror,
not fetch"). It rejected fetching because nothing could reach a sleeping Mac at 4am. The result:
65,240 files of one rep's Mac held on EC2, a 4.3 GB first upload that took the server down from
9 to 14 September, bank statements and credential files still on the server after the rep
deleted them, and $58 of AI reading in a day for 4,271 pages, 9 of them people. New Atlas has
the line now, and the wiki needs only what the documents say about people, not the documents.

## Considered options

- **Mirror the folders, as Old Atlas did.** Rejected for the outage, the cost and the copies
  above.
- **No wiki, only reading files when a question needs them.** It answers "what did we quote
  Acme?", but not "who can introduce me to someone at Northwind?": a route runs through people
  the rep doesn't know yet, and nobody can search for a name they don't know. It also has
  nothing while the Mac is asleep.
- **Read every file the folders hold.** Rejected for Old Atlas's junk: code repositories,
  non-English books, manuals. Files pass three filters first (the spec's Filters).

## Consequences

- Reading needs the Mac awake and running Atlas. The first fill and each day's run wait for it
  and carry on when it comes back, so a big Mac's first fill can take days.
- Reading runs in the engine that holds the Mac's line, woken by the Mac saying hello or being
  used and by a due-work check on that same engine loop, not as a row in `atlas worker` (`docs/adr/2026-10-09-jobs-are-rows-not-timers.md`): the
  worker is a separate process the Mac can't be asked from, and a reading without the Mac would
  only find it asleep.
- A changed file is fetched and read again; what Atlas wrote from its old version is replaced. A
  moved file is found by its fingerprint and only its place changes.
- A deleted file's learning stays on the pages, marked as from a file that is gone; the rep can
  ask Atlas to forget it.

The due-work check and bounded concurrent newest-first batches were accepted in
`2026-10-19-reading-uses-one-newest-first-flow.md`; daily cadence, source filters, and no mirroring remain.

The document-only source boundary is amended by `2026-10-19-atlas-may-save-useful-evidence-while-working.md`: useful evidence from email, meetings, and research may also feed the Wiki with its original source and date. The existing Mac document reading and no-mirroring behavior remain; this does not create a bidirectional copy between Wiki and Rolodex.

Still holds for the Rolodex (`2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md`): documents are read where they sit, through the Mac line, by the Rolodex's readings.
