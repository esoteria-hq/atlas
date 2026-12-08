# Calendar and meetings

`calendar.list` and the calendar's methods, recordings, and page asks (`page.ask`, `page.history`). Moved from `atlas/api/AGENTS.md`.

`calendar.list` reads the selected connected account's primary calendar, reports partial
listings, and retains recorded meetings. Provider failures return retained recordings with
calendar_problem so the UI shows the outage without hiding history. Unscheduled recordings
carry off_calendar and actual capture times; a stray recording (`store.meetings.stray`: no calendar
meeting, nobody spoke) isn't listed. A meeting carries no money (no `stake`). recording.rename changes their retained title
without changing immutable upload metadata or the Page ask identity. `calendar.select` persists that one connection in
config.yaml; `calendar.free_busy` (Find a time) reads busy times on that same selected account:
the user's across their own calendars (`mine`, null when none could say) and each guest's (null for
one Atlas can't see), at most 20 guests (getSchedule's one ask) and 62 days; a refusal, a missing connection or no answer is a `problems` line with
nothing seen and `incomplete`, never an RPC error. `calendar.offer` (Find a time's Offer these
times, `calendar_offers.py`, `contracts/calendar_offers.py`) drafts the email offering two or three
times as an `email.send` card, each time on the user's clock with its zone, from the selected
account (which must allow mail), and records the offer (`store/offers.py`) with the guest the user
named to pick for everyone (`decides_for_group`, one of the guests; absent, every guest must
agree), whom the email asks by name to pick for everyone; one side call may write the words
around the times, and when it fails, drops a time or never names that guest the plain draft goes. The engine's `calendar.offers` job (`offer_replies.py`, every 15 minutes
while an offer is open, resting otherwise) finds the thread once the email went and, whenever a
reply not from the user is new, has a side call read every such reply since the offer (oldest
first, with `must_agree`, the guests, and `decides_for_group`) into a status (picked, partial,
tentative, other_times, conflicting, none, unclear), the time, who agreed with their words and
who it waits on. Only `picked`, by every guest or by the one deciding for the group (a pick
short of that is read as partial), proposes one `calendar.change` card to book it (create,
`add_meet`, the guests), published at once; partial keeps following quietly, and the rest each
make the offer's stuck card say what the user can do; it ends an offer whose email was dismissed or
failed, and follows one for 14 days. `calendar.send_link` drafts the email with a meeting's join
link. Both answer with the card and then publish it as approval.request; their cards sit in hidden
`job` sessions no chat list shows. `calendar.create` accepts the user's explicit form submit and uses a stable request
UUID/provider idempotency key. It takes `by` (`pressed`, the default, or `spoken`: Find a time's
"Send the invite" said through Compose), which isn't part of the invitation's identity. A press
sends it however many guests (the user's click on the form that lists every guest); a spoken one
the floor holds (`floor.clear_of_floor`: more than ten guests) sends nothing and answers with its
pending `calendar.change` `card` in a hidden session instead, one per request id
(`invite_cards.py`, published as approval.request). `meeting.get` refreshes the provider invite and reads its latest recording, falling back to
the retained snapshot when the invite is deleted or unavailable; its recording carries the newest
write-up in parts (`write_up`: summary, decisions, risks, unbacked lines and this meeting's
promises only), null until the write-up is written and read (see Brief workflows).
`meeting.ask` and `meeting.history` keep a page conversation grounded by the engine's own invite
and transcript, excluded from ordinary chat lists/searches/history/resume. Page answers use the
same task admission as chat: clarification and fresh direction during sign-in resume its family.
Fresh direction never releases private Screen control; Hand back remains explicit. Resource and
reconciliation waits require their explicit task controls. `meeting.history` includes its retained `session_id`
for those controls. Task notices carry a typed meeting destination and active meeting views
suppress redundant notifications.

`recording.register` binds immutable capture metadata and checksum to a meeting. Authenticated
`PUT /recordings/{uuid}/audio` bounds the body to 400 MiB (about nine and a half hours at the
96 kbps both desktops record), streams it to an atomic file under `paths.recordings_dir`,
verifies its SHA-256, then acknowledges storage before asynchronous processing.
`create_app(meeting_transcriber=)` takes the fake in tests. The default is
`voice.chosen_speech.ChosenMeetings`, which reads the speech model `voice: speech_model:` chooses
for all listening at each recording (Parakeet v3 unless the user chose another in Settings ›
Speech): a local one through `voice.local_meeting_stt.ParakeetMeetings`. It cancels speaker bleed, runs it locally in
overlapping windows on each channel, and uses the desktop speaker timeline when present or local
Nemotron to label the system channel. The recording processor retains the audio for retry if the
first model download or transcription fails. `speech_model: deepgram-nova-3` under `voice:` selects
`voice.meeting_stt.DeepgramMeetings` (as does the older `meeting_transcription: deepgram` while
`speech_model` is unset), which sends the cleaned stereo FLAC or original recording
to Deepgram. Another cloud model (`voice.cloud_stt.CloudMeetings`) is sent each channel in 30 s
parts with the user's key; it answers text only, so its words are spread over each part and the
desktop's speaker timeline, when sent, tells the call's speakers apart. Both build whole lines for each speaker in the order they began. A transcriber
answers a `MeetingTranscript`: the turns, and whether the mic heard the
speakers, which the recording keeps in its `speaker_bleed` column (not its capture metadata, which
the Mac sends and can't know this) and `Recording.speaker_bleed` serves to the meeting's page;
the write-up's input leaves it out. Deepgram listens for the meeting's own names as keyterms (`voice.vocabulary.meeting_words`):
its organizer and attendees by their Rolodex names, each followed by their company's, never a
Left out person or a bare address; then `voice:`'s `keyterms` and the user's connected accounts'
names; then the attendees' colleagues, the Rolodex's other people at their companies, last in
touch first, since a name said that isn't listed can be heard as one that is. At most 12 go
(`meeting_stt.MOST_MEETING_KEYTERMS`): on a 34-minute call Nova-3 dropped minutes of speech with
26 or more. Names that can't be read (an unreadable Rolodex or config.yaml) leave the
recording heard without them. Each recording's request to Deepgram leaves one engine log line as
it ends, however it ends (`listened.log_listened`, INFO, or WARNING when it failed or
was cancelled): `Deepgram meeting <recording id>`, the seconds Deepgram measured, the bytes sent,
how long it was open, the HTTP status with Deepgram's `err_msg` or the error, and the words
returned, never the audio or the words. Deepgram listening has no price in the engine, so no cost
is recorded for it. Two jobs can process at a time, with local inference serialized. Startup
resumes interrupted jobs, and `recording.retry`
retries a failed transcript with its kept audio. `transcript.download` exports timed plain
text; `transcript.rename-speaker` corrects all matching speaker turns (without starting a new
write-up: `write_up.rewrite` does, on the user's ask).
No Brief/Write-up or proactive meeting job is started. Contracts: `contracts/meetings.py`;
details: `docs/specs/2026-10-10-calendar-and-meeting-recordings.md`. These meetings are the
Calendar page's (`store.meetings`, ids of their own); a Rolodex page's touches name the
meetings a reading found on the calendar by their source notes, never by these ids.

`page.ask` and `page.history` (`page_chat.py`, `contracts/page_asks.py`) do the same for a
Rolodex page and a document, `{page: {kind: rolodex | document, id}}`: grounded in the page's
text (by its path, people/priya-shah.md) or the document's: any document Documents lists, a
brief's body or a file document's words as the file reader reads them (a chat's file, a
routine's report, Atlas's own work's; with its `published_id` for a tool to read on), kept in one hidden session per
page (`store/page_asks.py`), left out of ordinary chat like a meeting's. Kind `person` (the old
person screen, by a Rolodex id) stays in the contract while the app sends it, and finds no page:
asking is refused, and its history is what was kept. A question on any of the three kinds of page runs with one shared instructions
text and its kind's line (`page_chat.page_instructions`) and reads as the page's contents,
headed with its kind, when it was read in the user's zone and what was cut for length (a
document's body past 16,000 characters; a meeting's write-ups past its 3 newest or 8,000
characters each), then "The user's question:" (`page_chat.page_question`, which
`meeting_chat.py` uses too). Their notices open the page: `person_id`, or the document's
`document_id`;
`notification.claim`'s `viewing_person_id` (and `viewing_document_id`) settles them in view.
`meeting.ask` acknowledges the accepted durable task before any progress events. It returns
status=streaming, session_id and task_id immediately; the page waits through cheap task reads,
while Stop and other controls use the same responsive socket. Closing the page or a request
failure does not cancel the accepted engine work.
