# A card stamps what it sends, and Atlas looks before asking

Status: accepted (2026-10-26); amended the same day for Slack messages and calendar updates, cancels
and answers, and again after review: a Slack message is found by its words, not a block id, and a
calendar read-back compares with the meeting as it stood before the card. Amended 2026-11-10: an
email's deciding look waits for its provider's lag too (Consequences).

An approved email or new meeting whose answer never came back (Gmail or Graph took longer than
Atlas waits, the connection dropped, the engine stopped mid-send) ended `unknown`, and the user
was asked whether it went. Nothing tied the email or event to its card, so Atlas could not look
for it, and a send tried again could go twice. Only a website send was looked for first, on its
own page (`site_sends.look_for_sent`).

Now an approved email, Slack message or calendar change is a **checked send**
(`atlas/approvals/checked_sends.py`, `GLOSSARY.md`): Atlas can tell from the provider whether it
went, so it looks before asking. Every approved email and every meeting a card makes carries its
**card stamp**, the card's id:

- **Gmail:** the email's Message-ID is `<{card id}@{sender's domain}>`, and it carries an `X-Ref`
  header holding the card id. Atlas finds it by `rfc822msgid:`, and, as Gmail may give a sent
  email a Message-ID of its own, by the header among the mail sent around the try.
- **Outlook mail:** Graph documents no way to choose an email's `internetMessageId`, so the draft
  carries a named single-value extended property (`Ref`) in a property set of Atlas's own, which
  Graph keeps on the sent message and filters Sent Items by.
- **Google Calendar:** the event's id is the card's id. Inserting it again answers 409 and sends
  no second invite; a read of that id says whether it was made.
- **Outlook Calendar:** the card's id is the event's `transactionId`, so Graph makes no second
  event for a retried create, and the same extended property finds it.

**A Slack message is found by what it is.** It goes out exactly as the user approved it, as
`chat.postMessage`'s `text` (or a file share's comment), with nothing added. Atlas looks in its
conversation (the thread, for a reply) from the try's start until `LANDS_WITHIN` after it ended
for a message from the user's own account whose words are the card's, as Slack gives them back
(`slack_sends.find_posted`, `slack_text.same_words`): Slack escapes a bare `&`, `<` or `>`, links
a bare address (`<https://…>`, an email as `<mailto:…|…>`) and may add a name to a mention, so
mentions compare by what they point at, links by their words, and the rest with the escapes
undone and spaces evened out. A file share with words is found the same way, as a message with
files; files shared with no words leave nothing to find. A DM or group DM the card was to open is
looked for among the user's conversations (`slack_finds.dm_with`, `group_dm_with`), never opened
to look: none means nothing was posted.

**A calendar update, cancel or answer needs no stamp.** Each is the same made once or twice, so
Atlas reads the meeting back. It can't tell from the meeting who changed it, so before the card's
first try it keeps the meeting as it stands (`connections.calendar.as_it_stands`, in
`checked_tries`), and compares the meeting read back with both (`connections.calendar.read_back`),
over what the change touches (an update its changed fields; an answer or a decline the user's
answer; a cancel the whole meeting):

- **As the card asked:** done. Times compare as moments, guests without the user, words with
  spaces evened out, Outlook's notes only as far as its preview goes.
- **Off the calendar after a cancel or a decline:** done, worded as what Atlas saw ("The meeting
  is off your calendar."): a cancelled Google event reads as gone, as does Graph's 404 or a 410,
  and Outlook usually takes a declined meeting off the calendar.
- **Still as it stood before:** not done, and a Try again is safe.
- **Anything else** (someone else changed it, or it is gone after an update or an accept, or Atlas
  couldn't read it before the try): Atlas can't tell, so the user is asked, and a Try again ends
  failed with nothing changed ("Someone changed the meeting since Atlas's last try…"), never
  making the card's change over someone else's.

The Calendar page's own New meeting form already did this with its `request_id`
(`atlas/api/calendar.py`, journalled in `calendar_creates`) and is unchanged.

**The header stays, under a neutral name.** Recipients and spam filters can read every header, so
the header and the Message-ID name nothing about the user or how the email was sent: `X-Ref` and
a random id, with no "Atlas" in either. The header is kept because the Message-ID alone is not
enough: Gmail is reported to replace a sender's Message-ID through its API while keeping a custom
header (docs.connectonion.com/blog/gmail-kept-the-body-and-changed-the-id), and without the header
an email Gmail renamed could not be told apart from the user's own mail, so a Try again could send
it twice. The Outlook property is not sent as a header and is named neutrally too.

Each checked send's latest try is kept (`checked_tries`): when it began, when it ended (Atlas
stopped waiting for its answer, recorded however the send ended), whether Atlas couldn't tell
whether it went, and, for a calendar change, the meeting as it stood before the first try.

**An unknown card is looked for before the user is asked.** It is published at once, saying
Atlas is checking whether it went (the card's `checking`, with no problem shown), and while it
reads so its task is not put on reconciliation and the Atlas card whose work prepared it is not
stuck. This holds however it became unknown: a lost answer, a send whose carrying out broke part
way, or a restart. Found, it ends sent with "Atlas checked: …". Not there, Atlas looks again once
the send could no longer land (`checked_sends.LANDS_WITHIN`, two minutes after the try ended; for
a try the engine stopped during, after Atlas first looked), and still not there it ends failed,
saying it didn't go, with Try again. When the provider can't say, or the look itself breaks, the
card stays unknown and the user is asked as before ("Not sure it sent. Look, then tell Atlas
whether it went through."), and a broken send's Atlas card is stuck. Cards a restart left unknown
are looked for at start. What Atlas saw is recorded on the card and on its task's step in one
transaction, so the two never disagree.

**A Try again never sends before the last try could no longer land.** Try again keeps the card,
so it keeps the stamp, and the meeting as it stood before the first try. The card reads that
Atlas is checking whether the last try went before it tries again; Atlas waits until
`LANDS_WITHIN` after the last try ended, then looks. Found, it sends nothing more and ends sent.
Not there, it sends. When the provider can't say, nothing goes and the card says to try again in
a moment; when the meeting was changed some other way, nothing changes and the card says so.

## Considered options

- **Keep asking the user (the old way):** safe, but a question for every lost answer, and a Try
  again after a "didn't go" that had gone sends twice.
- **Message-ID only:** Gmail is reported to replace a sender's Message-ID, so the header backs it.
- **Treat "not in Sent" as not sent at once:** a slow provider may still finish the send, and a
  Try again then would send it twice; hence the wait for `LANDS_WITHIN` before the deciding look,
  on the first try's look and on every Try again alike.
- **Stamps and a look first (chosen).**
- **Slack message metadata (`metadata` with an `event_payload`) as the Slack stamp:** Slack keeps
  it and hides it from readers, but takes it only from an app's own token
  (`metadata_must_be_sent_from_app`), and Atlas posts as the user with the user's token.
- **Slack's `client_msg_id`:** Slack's own apps set it, but `chat.postMessage` doesn't document
  it as something a caller may send, so nothing says Slack keeps one Atlas chose.
- **A Block Kit block id as the Slack stamp (built, then reverted):** Slack keeps a block's id and
  readers don't see it, but the message then goes out as `mrkdwn` sections rather than its text:
  `#channel` and mentions parse differently, words past 3,000 characters must be split, code
  blocks can break across sections, and the user may lose Edit in Slack. The posted message would
  no longer be exactly what the user approved, and a yes covers exactly what was shown.
- **Matching a Slack message by its words (chosen):** the user may have posted the same words
  themselves in the same conversation within those minutes; then Atlas says it went, which is
  true of the conversation, and a Try again posts nothing twice.
- **Stamping calendar changes too (an extended property on the event):** an update could carry
  one, but a cancel deletes the event and an answer changes only the user's reply; reading the
  meeting back answers all three the same way.
- **Comparing a calendar read-back with what the card asked alone:** a meeting someone else
  changed since reads as "not done", and a Try again would then overwrite their change.

## Consequences

The one assumption is `LANDS_WITHIN`: a send that Gmail or Graph finishes, or first lists, more
than two minutes after Atlas stopped waiting for it could be missed by the deciding look, and then
a Try again could send it twice. Every other path waits for that look: a Try again of a checked
send goes only once `LANDS_WITHIN` has passed since its last try ended and a look made after that
found nothing. A Try again therefore takes up to two minutes to go when its last try ended
recently (an email's longer, since the amendment below).

The rule "a half-done step is never repeated blindly"
(`2026-10-25-atlas-keeps-its-own-durable-tasks.md`) holds: Atlas now checks before it asks.

**Amended 2026-11-10: an email waits for its provider's lag too.** Two minutes was too short for
email. Outlook looks only in Sent Items, and Exchange may hold a send in the Outbox for minutes
(its sending limits); Gmail's search, which finds a sent email, can list a fresh send late. A send
still on its way was settled "didn't go" at two minutes, and a Try again, or the task's own second
SendEmail, then sent it twice. So each mail client says how long a send it took may stay out of
`find_sent`'s look (`Mail.sent_lags_by`: Gmail two minutes, Outlook eight), and an email's
deciding look, on the first try's look and on every Try again alike, waits for `LANDS_WITHIN` plus
that: four minutes for Gmail, ten for Outlook. Until then an empty look leaves the card unknown,
saying Atlas is checking, with no Try again. The cost is a longer wait: an Outlook card whose send
never went reads as checking for ten minutes, and so does a Try again after a send whose answer
was lost. A try the provider refused outright took nothing, so its Try again still waits only
`LANDS_WITHIN` (`checked_tries` records the refusal). Slack messages and meetings are read
directly, so they keep two minutes. A send held longer than its provider's lag can still be
missed.

**Still asked about.** The user is still asked whether it went for:

- a Slack message that shares files with no words: nothing tells it from the user's other shares;
- texts and notes on the Mac, a website send Atlas didn't find on its page, and every other card
  kind;
- any card whose provider can't say: the look fails, Slack asks Atlas to wait (it limits history
  reads for an app it hasn't listed), the conversation around the try holds more than
  `slack_sends._MOST_PAGES` pages, or the calendar can't be read;
- a calendar change whose meeting reads neither as the card asked nor as it stood before.

Slack giving a message back escaped and with its addresses linked is checked against Slack's
documentation and the fake, not yet on a real workspace.
