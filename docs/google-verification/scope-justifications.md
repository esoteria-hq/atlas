# Scope justifications

One section per scope Connect Google asks for. Each says the feature the user sees, the calls Atlas
makes, why the narrower scope can't do it and what would break, and where the demo video shows
it. Paste each section's "For the form" text into the Verification Center's justification for that
scope. Fill the `[mm:ss]` timestamps after recording.

The list is `GOOGLE_SCOPES` in `atlas/integrations/google.py`, once the branches
[README.md](README.md) lists are merged. Atlas asks for all nine in one sign-in, with
`access_type=offline`, `prompt=consent` and PKCE (S256), and doesn't use incremental authorization.
Contacts, Tasks, Meet and Forms are held back (`HELD_BACK` in the same file) until Google approves
this sign-in; each comes back later with its own justification (the decision record "Connect
Google asks for Gmail, Calendar and Drive alone", 2026-12-08, in `docs/adr/`).

What Atlas is, for every section: Atlas is a desktop assistant that runs on the user's own Mac. The
user asks it, in a chat, to work through their email, calendar and documents: find and summarize
mail, draft and send replies, file mail, schedule meetings, and write documents. It asks the user
before it sends an email or changes a meeting, unless the user turned on sending on its own.

## openid, userinfo.email, userinfo.profile

**Feature.** After the user connects Google, Connectors shows the connected account by its address
and name, and Atlas tells the user's own address apart from others.

**Calls.** One request to Google's OpenID Connect userinfo endpoint at sign-in (`account()` in
`atlas/integrations/google.py`). Atlas keeps the address and the name.

**Why these.** They are the basic sign-in scopes, and Atlas uses the result for three things:

- Connectors shows which Google account is connected, and Disconnect and Switch account act on it.
- Connecting the same address again updates that connection instead of adding a second one
  (`save_connection` in `atlas/store/connections.py`).
- Atlas knows which guest on an invite is the user (`_own_guest()` in
  `atlas/integrations/google_calendar.py`) and which address a reply goes from (`reply_to()` in
  `atlas/integrations/gmail.py`).

There is no narrower scope. Without them, Connectors couldn't say which account is connected,
connecting the same account again would add a second connection, and Atlas couldn't tell the user's
own place on an invite or the address a reply goes from.

**Video.** `[mm:ss]` Connectors shows "Connected as" the test address after the consent screen.

**For the form.** "Used once at sign-in to read the account's email address and name. Atlas shows
the connected account in its Connectors screen, uses the address to avoid connecting the same
account twice, and to know which calendar guest and which sender is the user."

## gmail.modify (restricted)

**Feature.** The user asks Atlas, in a chat, to work through their Gmail:

- find and read email ("what did Dana say about the contract?") and summarize threads;
- draft a reply, which Atlas shows on a card in the app, or saves as a draft in Gmail;
- send an email, after the user presses Send on the card (or on its own when the user turned
  that on, see below);
- file email when asked: archive, mark read or unread, star, and apply or remove labels;
- notice new email the user should act on, while Atlas runs.

**Calls** (`atlas/integrations/gmail.py`, `atlas/integrations/google_catalogue.py`,
`atlas/tools/any_product.py`):

- Read: `users.threads.list`, `users.threads.get`, `users.messages.list`, `users.messages.get`,
  `users.messages.attachments.get`, `users.history.list`, `users.getProfile`.
- Drafts: `users.drafts.create`, `users.drafts.get`, `users.drafts.update`.
- Send: `users.messages.send`, only from the email card's Send or a send the user allowed (the
  tools DraftExternalMessage and SendEmail). A raw send through Atlas's general Google tool is
  refused.
- The user's own addresses and signature: `users.settings.sendAs.list`, read by Atlas's own code
  (`atlas/integrations/gmail.py`) and never offered to the model.
- Filing: `users.messages.modify`, `users.messages.batchModify`, `users.threads.modify` (add or
  remove labels, which is how Gmail archives, marks read and stars), and `users.labels.create`,
  `patch` and `update`. These run through Atlas's general Google tool (RunGoogleMethod) when the
  user asks.

**What Atlas refuses in code.** Atlas never trashes or deletes mail. `_refusal()` in
`atlas/integrations/google_catalogue.py` refuses every method that is an HTTP DELETE or named
delete, clear, emptyTrash or trash: `messages.trash`, `messages.delete`, `messages.batchDelete`,
`threads.trash`, `threads.delete`, `drafts.delete` and `labels.delete`. `body_refusal()` refuses a
label change that adds `TRASH`. The model is told: "Atlas never deletes in the user's accounts. The
user can do it themselves." Atlas's general Google tool never offers, reads or changes a
`users.settings.*` method (forwarding, filters, delegates, send-as), and refuses a raw
`messages.send` or `drafts.send`: sending goes only through the email card.

**Why not a narrower scope.**

- `gmail.readonly` can't create drafts, send, or change labels. Drafting replies, sending, and
  archive, mark read and labels would all break.
- `gmail.metadata` can't read message bodies, search with Gmail's query, or open attachments.
  Reading and summarizing email, the core feature, would break.
- `gmail.compose` or `gmail.send` with `gmail.readonly` covers reading, drafts and sending, but
  not `messages.modify` or `threads.modify`. Archive, mark read or unread, star and labels would
  break.
- `gmail.labels` lets an app create and edit label names, but not put a label on a message or
  take one off. It doesn't help with archive or mark read.
- `gmail.modify` is the one scope that covers reading, drafting, sending and changing labels on
  messages, and it can't delete mail permanently. It is narrower than full mail access
  (`https://mail.google.com/`), which Atlas doesn't ask for.

**Sends and the user's approval.** Every email Atlas writes appears on a card in the app with a
Send key, and nothing goes until the user presses it. The user can let Atlas send on its own in
narrow cases: they ask it to send in a chat (SendEmail), turn off drafts for that account, or
turn on Allow automatically for the recipients of work Atlas started. Even then, Atlas's safety
reviewer checks the send when the work read an email or a web page, and an email to more than 10
people, with an attachment, or with a link to a private file always waits for the user
(`send_clear` in `atlas/tools/action_decision/floor.py`, `atlas/tools/action_decision/sends.py`,
`atlas/tools/auto_review_gate.py`).

**Watching for new mail.** On the Mac, Atlas checks for new mail by asking Gmail for changes since
its last read (`users.history.list`), about every three minutes while it runs
(`READ_UNTOLD_MAIL_EVERY` in `atlas/api/quiet_sources.py`). It doesn't use Gmail push
(`users.watch`) on the Mac: push needs Esoteria's server, which the Mac app doesn't use.

**Video.**

- `[mm:ss]` Atlas searches the inbox and summarizes a thread; the same thread is open in Gmail.
- `[mm:ss]` Atlas drafts a reply; the card shows it; Save as draft puts it in Gmail's Drafts.
- `[mm:ss]` The user presses Send; the email shows in Gmail's Sent.
- `[mm:ss]` The user asks Atlas to archive and mark read a newsletter; Gmail shows it out of the
  inbox and read.
- `[mm:ss]` The user asks Atlas to delete an email; Atlas says it can't.

**For the form.** "Atlas is an email assistant on the user's own computer. The user asks it in a
chat to find and summarize email, draft replies, send email and file email. Atlas uses
gmail.modify to (1) read and search messages and threads to answer and summarize, (2) create and
update drafts, (3) send an email after the user presses Send on the draft in Atlas, and (4) archive,
mark read or unread, star and label messages when the user asks, through messages.modify and
threads.modify. Narrower scopes each break one of these: gmail.readonly can't draft, send or change
labels; gmail.metadata can't read bodies or search; gmail.compose or gmail.send with gmail.readonly
can't archive, mark read or label (messages.modify is not allowed); gmail.labels can't put labels on
messages. Atlas never deletes or trashes email: its code refuses every trash and delete method and
any change that adds the TRASH label. It never changes Gmail settings (forwarding, filters,
delegates). The demo video shows each use at the timestamps given."

## calendar

**Feature.** The user asks Atlas about their schedule and to arrange meetings:

- "what's on tomorrow?", "when am I free on Thursday?", briefs before meetings;
- book a meeting with guests and a Meet link, move it, accept or decline an invite;
- cancel a meeting the user organizes.

Every change waits on a card for the user's yes, unless the user set calendar changes to Always
allow. Even then, cancelling, and any change that tells more than 10 people, keeps its card
(`_CALENDAR_KEEPS` and `MANY_PEOPLE` in `atlas/tools/action_decision/floor.py`).

**Calls** (`atlas/integrations/google_calendar.py`, `atlas/integrations/google_calendar_reading.py`):

- `calendarList.list`: which calendars are the user's, and each one's time zone.
- `events.list` and `events.get` on the user's own calendars.
- `freeBusy.query`: free time for FindFreeTime.
- `events.insert` (with guests and a Meet link), `events.patch` (move, accept, decline) and
  `events.delete` (cancel a meeting the user organizes), each behind a card the user says yes to
  (EditCalendarEvent, card kind `calendar.change`).
- Through Atlas's general Google tool, when the user asks: other Calendar methods such as
  `calendarList` and `calendars` insert and patch, `settings.get` and `settings.list`, `quickAdd`
  and `instances`. Calendar sharing (`acl.*`) and deleting or clearing calendars are refused in
  `atlas/integrations/google_catalogue.py`, and a raw `events.delete` is refused too: cancelling
  goes only through the card.

**Why not a narrower scope.**

- `calendar.readonly` and `calendar.events.readonly` can't book, move, answer or cancel. Scheduling
  would break.
- `calendar.events` covers events but not `calendarList.list` or `freeBusy.query`. Atlas would not
  know which calendars are the user's or their time zones, so it would read and book on the wrong
  calendar or at the wrong hour, and Find free time would break.
- `CHECK:` Google now offers finer calendar scopes (`calendar.calendarlist.readonly`,
  `calendar.freebusy`). `calendar.events` with those two would cover the calls Atlas's own code
  makes, but not the general Google tool's calendar and settings methods. Decide before submitting:
  keep `calendar` and defend the general tool, or switch to the three narrower scopes and refuse
  the rest. `calendar` is a sensitive scope, not a restricted one, so it doesn't change the CASA
  assessment either way.

**Video.**

- `[mm:ss]` Atlas lists tomorrow's meetings; Google Calendar on the web shows the same.
- `[mm:ss]` Atlas finds a free slot and proposes a meeting; the card shows it; the user presses
  Book; the event appears in Google Calendar with the guest and a Meet link.

**For the form.** "The user asks Atlas about their schedule and to arrange meetings. Atlas reads the
user's calendar list (to know which calendars are theirs and their time zones), reads events, finds
free time with freeBusy, and creates, moves, answers and cancels events. Every change waits on a
card in Atlas until the user approves it, unless the user chose to let small changes go on their
own; cancelling, and any change telling more than 10 people, always waits. Cancelling applies only
to meetings the user organizes. calendar.readonly and calendar.events.readonly can't create or
change events. calendar.events alone doesn't allow calendarList.list or freeBusy.query, so Atlas
couldn't tell the user's calendars and time zones apart or find free time. Atlas never shares a
calendar (ACL methods are refused in code) and never deletes a calendar."

## drive.file

**Feature.** When the user asks Atlas to write a document, sheet or deck, Atlas puts it in the
user's Google Drive, in a folder named "Atlas", as a Google Doc, Sheet or Slides file the user can
open and share. Atlas can also save a file to Drive when asked (UploadFile), and later find, read
and update the files it made, read and answer comments on them, and share one when the user asks.

**Calls** (`atlas/integrations/google_drive.py`, `atlas/connections/google.py`,
`atlas/integrations/google_observation.py`):

- `files.create` (the "Atlas" folder, and a resumable upload converted to a Google Doc, Sheet or
  Slides file), `files.get`, `files.export`, `files.list`, `comments.list`.
- `changes.getStartPageToken` and `changes.list`, to notice changes to Atlas's files and comments
  on them.
- Through Atlas's general Google tool, when the user asks: `comments.create` and `update`,
  `replies.create` and `update`, which Atlas allows only on a file it made, and
  `permissions.create` to share one, which always waits for the user's yes on a card.
- Refused in code: `files.delete`, `files.emptyTrash`, `permissions.delete`, every other delete,
  and `files.update` that sets `trashed`.

**Why this scope.** `drive.file` is the narrowest Drive scope: Atlas sees only files it created, and
search finds only those (`_only_atlas_files()` in `atlas/tools/files.py` tells the model so).
Atlas doesn't ask for `drive.readonly` or `drive`.

**What breaks without it.** Atlas couldn't save what it writes to the user's Drive, so a document,
sheet or deck the user asked for would exist only inside Atlas, and Atlas couldn't find or update
it later.

**Video.** `[mm:ss]` The user asks for a short Doc, a Sheet and a deck; the "Atlas" folder in Drive
shows the three new files.

**For the form.** "Atlas creates the documents, sheets and decks the user asks for in a folder named
Atlas in the user's Drive, and saves files there when asked. It reads and updates those files
later, and shares one only when the user approves it. drive.file is the narrowest Drive scope and
gives Atlas access only to those files. Atlas never deletes Drive files (refused in code)."

## documents, spreadsheets, presentations

**Feature.** The user gives Atlas a link to a Google Doc, Sheet or Slides file they already have
(pasted in the chat, or found in an email) and asks it to read it or change it: "summarize this
plan", "add these three deals to our pipeline sheet", "fix the date on slide 2".

**Calls** (`atlas/integrations/google_documents.py`, `atlas/connections/google.py`):

- Read: `documents.get` (with tab content), `spreadsheets.get` and `spreadsheets.values.batchGet`,
  `presentations.get`. Atlas tries Drive first and, for a file Drive won't show it, reads it by its
  ID from the link (`file_id()` parses docs.google.com and drive.google.com links).
- Edit, when the user asks, through Atlas's general Google tool: `documents.batchUpdate`,
  `spreadsheets.batchUpdate`, `spreadsheets.values.update`, `append` and `batchUpdate`,
  `presentations.batchUpdate`. An edit that deletes something the file holds (a document's tab, a
  sheet, rows or a range, a slide or shape) always waits on a card, and an edit by position must
  name the revision it was worked out from, so Google refuses it if the file changed meanwhile
  (`atlas/integrations/google_catalogue.py`).

**Why these are full-access scopes.** Atlas reads and edits the user's existing files by their
link, which `drive.file` can't reach. Short of all of Drive, these are the only scopes that reach a
file Atlas didn't create. These three are sensitive scopes; Gmail's is still the only restricted
one Atlas asks for.

**Why not a narrower scope, and what breaks.**

- `drive.file` gives access only to files Atlas created or that the user opened with Atlas through
  Google's Picker. The user's own documents, which they link in a chat or receive in an email, would
  be unreadable and uneditable: "summarize this plan" and "add these deals to our pipeline sheet"
  would both fail. Atlas is a desktop app whose requests come in a chat, with no web page to host
  the Picker.
- `documents.readonly`, `spreadsheets.readonly` and `presentations.readonly` can read but not edit.
  Updating a sheet or fixing a document the user asked for would break.
- These three are narrower than `drive` or `drive.readonly`: they don't let Atlas list or search
  the user's Drive or touch other file types. Atlas reaches a file only by the link the user gives.

**Video.**

- `[mm:ss]` The user pastes a link to a Doc made in Google Docs beforehand; Atlas summarizes it.
- `[mm:ss]` The user asks Atlas to add a row to an existing Sheet; the Sheet on the web shows the
  row.
- `[mm:ss]` The user asks Atlas to change a title on an existing Slides deck; the deck on the web
  shows it.

**For the form.** "Users link Atlas to Google Docs, Sheets and Slides files they already own, in a
chat or in an email, and ask it to read or edit them (summarize a document, add rows to a sheet,
fix a slide). drive.file only reaches files the app created or that the user picked with Google's
Picker, which a desktop chat app has no page to host, so the user's own files would be
unreachable. The readonly variants can't make the edits the user asks for. These scopes are
narrower than drive or drive.readonly: Atlas can't list or search the user's Drive and reaches a
file only by the link the user gives."
