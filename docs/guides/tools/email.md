# Email

The email tools: searching and reading mail across accounts, a thread as the model sees it, unsent drafts, what already waits on a thread, times and invitations. Moved from `atlas/tools/AGENTS.md`.

- Tools for the user's connections (`email.py`: `SearchEmailThreads`, `ReadEmailThread`) are async,
  always offered (no `check_fn`, so a session's pinned tools don't depend on what is connected
  yet), and answer plainly when nothing is connected or an account isn't. They search every
  connection at once and label each result with its account; a mailbox that fails is named under
  `"problems"` while the others still answer. Text is cut to a fixed size with a note saying how
  to narrow the request, and a thread whose messages were cut is saved whole (`saved_whole`).
  A thread shown to the model (`ReadEmailThread`, whole and saved; `mail_evidence.snapshot`;
  `mail_evidence.whole`, the `current_thread` of every proactive mail read) carries each
  message's words, never its HTML or the pictures inside it (bytes no Observation can keep;
  the card reads those from the mailbox, `approvals.email_original`), and gives each unsent
  draft a `draft` field right after its id, `mail_types.UNSENT_DRAFT` ("Unsent draft, saved in
  the user's mailbox: nobody has received it."), and a message sent none; `ReadEmailThread`'s
  note counts them ("Read 2 messages, 1 of them an unsent draft."). It also gives what already
  waits about the thread or its people, whichever run made it (`store.related_work.about`):
  `waiting_cards`, the cards still waiting for the user that reply on the thread or write to them
  (id, kind, summary, when proposed, who it reaches, its words), and `UpdateOpenItems`, the open Open
  items citing the thread among their sources or naming those addresses; each only when there
  are any. Plain facts, no rule: the model builds on what waits instead of contradicting it.
  Each of those reads gives every message's `date` on the user's clock, an ISO 8601 time in
  their zone (`"times_in"`; UTC while it is unknown), never the Date header's own zone, and an
  invitation's event read from its calendar part (`MailMessage.calendar`, Gmail's text/calendar
  part) as `"invitation"`: what the email is (an invitation, an updated one by its SEQUENCE, a
  cancellation, a reply), its times in the user's zone and in its own TZID's when that keeps
  another clock, for a repeating one its RRULE, first time and next time after now, the one
  occurrence it changes (RECURRENCE-ID) and its zones' `"clock_changes"`
  (`atlas/mail_times.py`). So no time is read off a header's zone or worked out from an
  invitation's words, which give times as they were on the day it was sent (issues 47 and 48
  of 2026-11-03). Outlook's meeting messages carry no calendar part this way; they get none.
  `SearchEmailThreads` days begin at midnight in the user's timezone (`config.rep_timezone()`): Gmail's
  sent as Unix seconds, as Gmail reads a bare date as midnight Pacific time; Outlook's as that
  instant in `$filter`, or, beside words, as KQL `received` dates a day wider either side (KQL
  takes a date as a whole day in a zone Graph doesn't name) with the exact days kept after.
