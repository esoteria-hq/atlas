# Documents and briefs

The Documents page and how briefs are made and delivered. Moved from `desktop/AGENTS.md`.

- Documents (`app/documents/`): today's first, the kinds under tabs (Everything, Morning
  briefs, Meetings, Routine reports, From your chats, From Atlas for Atlas's own work's; an empty
  tab hides; `documents-words.ts`), what the engine lists
  (`document.list`: briefs, chat documents, routine reports and own-work documents, each for its
  window, `atlas/api/written_documents.py`), a reader with its section index (a file's document
  shows its preview and keys instead: Download, and Open the chat, which opens `DocSummary.session`,
  the chat a Subagent's file was made for, or, for a routine report, Open the routine; a Canvas
  draws in its frame, `FileBody`'s `CanvasFrame` as in the side pane), Earlier and Later in place (`navigator.replace`, so Back leaves the series), and opening
  stamps it read. It has no row in the rail: Library's is lit, and its crumb goes back there. ⌘K lists it (`ELSEWHERE` in `nav.ts`). Home's
  Updates lists every document made today but a chat's, read or unread (the unread in full ink), among the day's Findings and Results (`app/home/HomeOutput.tsx`), leaving out a brief
  whose run is a Finding on Home (`DocSummary.taskId`). A document's sources open where they lead (Open it).
  Every document's cover, row, leaf on Home and the reader's head has one shape
  (`documents-words.ts`): a top line of its kind and where it came from (`topLine`: `Routine
report · Pipeline check`, the engine's `made_in` as `DocSummary.from`) with its time, a heading
  (`headingOf`: the engine's title, a morning brief's its headline, or its day when the title
  only says its kind again, as an older morning brief's does) and its line (`DocSummary.line`, the
  engine's `preview`, already cut at a sentence's end or a whole word; the desktop never cuts it).
  A web page or a Canvas has its own icon
  (`docIcon`, `dashboard`). Sources are never on a card; the reader keeps them folded at the bottom.

## Brief workflows

See `docs/specs/2026-10-12-brief-skills-and-delivery.md`: effective personal skills replace bundled
brief packages completely, with enforced source queries. Built-in routine occurrences produce
morning, pre-meeting and transcript-ready write-ups through independent durable Tasks. Completed
Markdown is retained for document readers, meeting context and notification destinations. Each
finished write-up is then read into parts (`atlas.api.write_up_parts.WriteUpReader`, woken by brief
delivery: one strict-JSON side call at the `rolodex` effort, recorded as task `rolodex`), written to
the user ("you") with a figure the machine transcript garbled given as heard and called unclear: summary,
decisions, risks and the meeting's promises, each decision and promise kept only when its quote is
in the transcript (the rest listed as unbacked), each risk `said` (with its quote) only when its
quote is there and otherwise Atlas's own reading (`inferred`), each promise the user's
(`whose: "user"`), theirs or unclear with its `condition` or hedge as said, and the moments
worth finding (each backed by its quote), stored in
`write_up_parts` and `meeting_promises`
(`store.write_ups`) and carried by `meeting.get`'s `recording.write_up`; a promise with someone the
Rolodex knows on the meeting also opens their commitment on the meeting's touch. A failed reading
is kept as failed and never asked again; the page then shows the write-up's Markdown. Acting on it
(`api/write_up_handlers.py`, `contracts/write_ups.py`): `write_up.tell {recording_id, index,
answer}` files one of the user's promises as a chat task of its own (its message only the
promise picked and the user's answer to what Atlas needed, `write_up_handlers.asked`, which the
Write-up tab's `askedOf` matches; what Atlas read of it from the meeting follows for the model
alone, labelled as Atlas's guess;
`meeting_promises.task_id`, shown as the promise's `filed`), the same task again while it runs, or
`busy` when unfinished tasks reach `execution.queued_tasks` (brief admission's limit);
`write_up.rate {verdict up|down|null, note?}` keeps the verdict in `write_up_verdicts`, and every
later write-up's instructions carry the five newest verdicts with their notes;
`write_up.rewrite` admits a new `post` edition that `replaces` the newest (refused while one is
being written; a write-up that couldn't be written is tried again instead, the stuck edition
itself when it waits on the user), and `write_up.undo_rewrite` marks it stale (stopping it if still going) so the
earlier one is the meeting's again; a rewrite that ends without words is set aside by
`briefs.publish`. A corrected speaker name no longer starts a write-up: the user asks for the
rewrite.
