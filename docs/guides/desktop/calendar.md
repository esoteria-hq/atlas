# The Calendar and meetings

The Calendar, a meeting's page, the main process's meeting recorder and a meeting's task. Moved from `desktop/AGENTS.md`.

- The Calendar (`app/calendar/`) is a Day (`DayView.tsx`) or a Week (`WeekGrid.tsx`, `calendar.css`);
  Day or Week is picked in the head. Day is walked sideways, 160 px an hour, and has three parts
  (`lane.css`):
  - The month in one line (`DayStrip.tsx`), each day with its meetings where they fall on it and a
    frame round the hours in view. A press goes to a day, a pull runs through them, and the arrows
    move by day and week, Page Up and Page Down by month.
  - The lane (`DayLane.tsx`). `day-lane.ts` lays the month's days, and the day either side of it,
    end to end: 8 am to 8 pm, more when a meeting or now is outside that, and a night folded into a
    gap whose moon key opens its hours. What has gone is dots. A meeting (`MeetingLeaf.tsx`) stands
    at its hour with a bar as long as it lasts; ones whose leaves would meet step down in rows, and
    a leaf short of room drops to two lines, then one. Pressed, it opens where it stands: who is on
    it, its brief, write-up and transcript (one quiet line when nothing was recorded), Join and Open
    the meeting. A day's next meeting opens by itself unless that would hide another (`wouldCover`);
    once today's are over it is the last. An all-day event stands by its day's name.
  - What comes next (`ComingUp.tsx`), two rows of it where the window has room and there is that much
    ahead. Once the lane is past the user's next meeting, `NextUp` names it at the end of the day's
    own line, gone while the meeting itself is whole in view.

  `use-day-walk.ts` says where the lane arrives (now a third in), which day it has been walked into
  and what the keys do: Left and Right go between meetings, Page Up and Page Down a view, Home and End
  the day's ends, Escape closes the open meeting. A letter is never a key here: typing opens the box. `lib/use-lane-scroll.ts` and
  `lib/lane-stride.ts` move it, by time and not by frame, and hold the same hour in place when the
  days under it change width. A free hour under the pointer (`free-hour.ts`, in Day and Week) offers
  a half hour; pressed, or pulled as long as it should last, it opens New meeting on that time.
  Every pull goes through `lib/until-let-go.ts`, so Escape puts back what it changed.

  Every time here is on the user's own zone (`useRepZone`), never the computer's: `lib/day-clock.ts`
  reads and sets a zone's clock, `lib/time.ts` puts it in words, and the functions in
  `calendar-words.ts` take the zone last. A day is a plain `Date` whose year, month and day alone
  count. Pass the zone; leaving it out means this computer's clock.

  Its row in the rail is under Needs you, and stays lit on a meeting's page. `useMeetings` reads a
  window of time; the month on screen and this month are read apart, so the line always speaks of
  today, and `page-reads.ts` reads the user's month ahead by the same zone. A meeting's documents and
  Open the meeting open the Meeting page on the document pressed. Join (`use-join.ts`) opens the
  call's link in the browser through the bridge (`window.atlas.links.open`, which only lets web and
  mail links out) and notes it in `store/joined.ts`, so the Calendar and the meeting's page both say
  In the call until it ends. Its view (month, day, open meeting) is remembered for Back. With no
  calendar, or an Atlas that can't read one yet, the days are dimmed and `inert` under one Connect
  key. Find a time
  (`FindTime.tsx`) is a window over the page (`Modal`, Rule B): one Escape closes it or the
  by-hand form that takes its place (a field with words typed gives up focus first), and closing
  leaves focus on New meeting (Rule C.5). It offers free blocks only from a read of the user's own calendar: a failed
  read (an error, `calendar_problem`, no calendar) shows no blocks, says so and offers Try again; an
  `incomplete` one shows what it found under a note that a time may clash. A meeting the user
  declined holds no time (`holdsTime`, as free/busy counts it): its slots are offered and the
  week doesn't draw it. Its Who field (`GuestsField.tsx`) searches the Rolodex as the user types
  (`rolodex.pages` with `words`, as ⌘K does), and adds a person by their first address; Enter
  before the Rolodex answers waits for it rather than adding the typed letters. Beside it,
  `sources.freeTime` (`calendar.free_busy` on the selected account) gives the busy times of the
  user's other calendars and of each guest: the blocks and Atlas's pick keep clear of them, the week
  draws them hatched (`unnamedBusy` leaves out what a named meeting already covers), and a guest
  Atlas can't see (null, not an address, or past the read's 20) is named. A busy read that
  couldn't hear from every calendar of the user's makes the read partial too. Offer these times
  (two or three blocks) is `sources.offerTimes` (`calendar.offer`; with two or more guests,
  Who picks the time names one to choose for everyone, `decides_for_group`, else everyone agrees), and a meeting row's Send the
  link is `sources.sendLink` (`calendar.send_link`): the engine answers with the email's card
  already on Approvals, so their toasts ("It waits on Approvals for your yes") follow the answer,
  and a refusal says why instead; neither starts a chat. Send the invite (one block), clicked, goes
  at once: `calendar.create` with `by: "pressed"`. Said, Take Atlas's pick, Show next week and
  Offer these times go at once; Send the invite is a `sends` phrase that waits out Compose's phrase
  Undo, then its `spoken` books it `by: "spoken"` (the Undo after a decision is retired,
  `docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md`; an engine refusal still
  shows where the phrase shows); past ten guests the engine answers with the invite's card instead
  (`sources.createMeeting` gives null), so Find a time closes and its toast says it waits in Needs
  you. A calendar card whose event gets a call
  link (`CalendarChange.conference`, as the booking card for a guest's pick has) says so.

- A meeting (`app/meeting/`): the time it stands in runs across the top (its day before the call,
  the recording's voices after, `RecordingShape.tsx`), what was written is under it, and at the
  right one card has the invite and the recording, with Rename. From a window 1,240 px wide a
  recording's transcript stands on that card (`TranscriptBeside.tsx`) and has no tab: pointing at a
  promise or a risk lights the line it was said on there and on the recording (`quoted.ts`), and its
  words aren't said again on the card. A voice no one has named, with one guest it could be, asks
  "Priya?" (`voices.tsx`); Atlas can't tell a voice, so it never says so by itself. Join and Record audio/Stop are in the head;
  In a narrower window Show transcript and Download transcript stand together. A call that is over
  and has its recording offers no Record audio. Times read `4 to 5:30 pm` (`lib/day-clock.ts`). Its guests (`calendar/meeting-people.ts`) leave out the
  user, by `rep.get`'s `addresses` (`Rep.addresses`) and a card's own account; up to six show one <!-- allow-word: rep -->
  by one (`MeetingPeople.tsx`), past six as one line (`calendar/MeetingGuests.tsx`: faces,
  the names Atlas knows, "and N others", the count, "organised by" from `Meeting.organizer`, See
  all opening a `Window` of everyone, People you know first, with Find someone). The Calendar's open
  meeting and an invite's card (`CalendarShown`) show the same line. A window gives focus back to
  the key that opened it. The transcript is independent of any write-up, shows
  capture caveats and timed speaker turns, supports speaker corrections and plain-text download
  through `window.atlas.files.saveToDownloads`, and offers retry when transcription fails. Under
  its label, folded or shown, a recording whose mic heard the user's speakers
  (`Recording.speaker_bleed`) carries one line suggesting headphones next time
  (`record-words.headphonesNextTime`); a recording with none shows nothing there.
  What is asked here keeps `meeting-page:<meeting id>` before and after recording. The engine reads
  its retained invite and transcript for each ask; client-provided page lines never supply its
  ground. Once the engine has read the write-up into parts (`Recording.write_up`), the Write-up
  shows them (`WriteUpTab.tsx`: summary, decisions, risks, the user's promises as cards with Ask
  Atlas to do it, theirs, and what the transcript didn't back); until then, or when it couldn't,
  the write-up's Markdown. The page shows that meeting's promises only; a person's page keeps every
  promise with them. Ask Atlas to do it and Tell Atlas file the promise through `write_up.tell`
  (where `sources.tellAtlas` is null, as in tests, they ask in a new chat, `askInBackground`);
  once filed it shows the engine's `filed` as Atlas is on it, Waiting on you or Done
  (`record-words.commitmentState`), never Done for a chat that only answered, and its head wears
  a check only once Done (an open one, a clock); the
  thumbs and the note after a thumbs down go to `write_up.rate`; after a speaker rename, Rewrite
  the write-up calls `write_up.rewrite` and waits until the rewrite is the meeting's write-up
  (`live-meetings.ts` reads `meeting.get` again), and its Undo and Put the earlier write-up back
  call `write_up.undo_rewrite`. A brief or write-up Atlas couldn't write (`brief_state` or
  `write_up_state` `failed`) says so on its tab with Try again (`MeetingsApi.retryBrief`:
  `brief.generate` for the meeting; `MeetingsApi.retryWriteUp`: `write_up.rewrite`).
  Unscheduled meetings carry offCalendar, a microphone marker and an honest missing-invite line;
  Rename changes their retained name without changing upload metadata or Page ask identity.
  Calendar and the tray can start Record a meeting without an invite.
  New meeting writes a real invite with a stable submission id; one account picker controls the
  connected primary calendar, persisted by `calendar.select`.

- `main/meetings/` lives for the app's lifetime, beside Dictate/Compose: a consent controller,
  dedicated native stereo capture child, durable outbox and recovery, microphone-backed call
  detection, and Mac model download/inference. The outbox uploads recordings in turn. A
  recording with a problem of its own (unreadable details, another sign-in's, no audio, or a
  server refusal of it: register's INVALID_PARAMS, an upload's 400 or 413) stays on the computer
  and the rest go on; a refused one isn't streamed again until the app restarts. Any other
  failure would fail every recording, so the line stops and says why in `problem`: 401 sign in
  again, 402 the plan, anything else the server unreachable. The capsule has meeting-offer and meeting-check-in
  views (`capsule/MeetingViews.tsx`, `meeting.css`): an offer is a card over the capsule (a call
  holding the mic: Record audio; a meeting about to start: when, its time and app, who else is on
  it by `MeetingPorts.repAddresses`, Open brief once its brief is ready, Join & record), and the
  check-in is the capsule itself (the take's clock, Keep, Stop). Each runs a red line out with its
  minute (`closesAt`/`stopsAt`, `waitMs`); a meeting's first reminder that runs out is asked
  once more as it starts, any other offer is Not now. Detection reads full Mac tab lists, then titles/calendar evidence, debounces and watches
  rooms; shorter reconnects preserve refusals. An offer waits while the capsule is busy and
  withdraws when its call ends; confirmed room changes finish a take before fresh consent.
  A displaced or expired offer settles as Not now; only a positive answer starts recording.
  The capsule closes once the user answers; a started take says "Recording. Stop from the menu
  bar." and lives in the tray's clock and Stop. Every two hours "Still in the meeting?" rests under
  every other view (`CapsuleWindow.rest`) until answered: Keep recording asks again two hours
  later, and no answer within a minute of it showing stops the take and says why. A start checks the microphone first (`micNeeded()`, which the
  Calendar's key answers with Open Microphone settings), the recorder's failures and mid-take
  warnings are said in the user's words (`capture.ts` `startFailure`; raw lines go to the log),
  and each stop is said with the `recording-stopped` cue and the capsule's line, never a system
  notification. Stop waits 15 seconds for graceful finalization, three after termination and two
  after forced termination (`stop-recorder.ts`); escalated stops are interrupted, even with exit
  zero. The outbox keeps recoverable audio, and the capsule claims it is saved only after the
  outbox succeeds. Startup failure uses the same bounded cleanup.
  Closing the main window keeps capture running, Quit spools first, lock/suspend stops a partial
  take, and retries keep audio until the engine confirms atomic storage. See
  `docs/specs/2026-10-10-calendar-and-meeting-recordings.md` for the contract and platform details.

Meeting-page work uses DurableTaskPanel, keyed by the retained
session returned by meeting.history, including live resumed results. MeetingTaskProgress binds
the owned Screen and renders Take over/Hand back controls; switching pages clears its selection.
NotificationTarget carries session_id and an optional
meeting_id through native alert clicks; renderer navigation opens that meeting's page with its
task's progress brought into view (`tab: "task"`) when present. notification.claim receives viewing_meeting_id for focused meeting pages so their notices
stay quiet while their task is visible.
