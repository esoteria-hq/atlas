# Each source is read by one job: the upkeep reads the chats, the reading reads the mail

The memory upkeep and the Rolodex reading each read one set of sources, and hand each other what
belongs to the other. The upkeep reads what the user says to Atlas (chat, Compose, the discussion
of a card) and never the inbox. The reading reads mail, calendar, the CRM, Slack, iMessage and the
Mac's documents, and no longer the user's chats: `session_search` left its toolset, and the hourly
reading's message no longer lists the chats, Compose presses and routines' runs since the last.

The two jobs hand over in both directions:

- When the upkeep finds a fact about another person, company or group in what the user said, it
  leaves a Rolodex note (`left_by="upkeep"`), which the next reading applies as **You said**.
- When the reading finds a lasting fact about the user or their business in an email the user
  sent or a Slack message they wrote, it calls `memory_you_said`. Code checks that the user wrote
  it and that the words are in the part they wrote (not what it quotes, forwards or shares), and
  keeps a line `handed_to_upkeep` in the daily file. The next upkeep pass decides what it
  changes, with the email or Slack message as evidence, and marks it `taken_by_upkeep`. The
  reading never writes USER.md or MEMORY.md.

A note from a run the user's own words started used to be checked by the reading, which read that
chat with `session_search`. Code now makes the check: the reading is told that the note is the
user's word only when the note's words are in a message the user wrote in that run's session.

Before this, both jobs read the chats, so a fact the user said about Sam could reach Sam's page
twice, worded two ways, and the reading spent its daily limit going through chats the upkeep had
already read. Routines' runs, which the reading also read, leave Rolodex notes for what they learn
(`2026-10-30-only-the-users-own-runs-and-the-reading-write-rolodex-pages.md`). With one job per
source, each fact has one way in and one place where its source is checked.

What we give up: a reading can't look back through a chat for something about a person that the
upkeep didn't turn into a note. The upkeep reads every message the user writes to Atlas, so such
a fact would be one its model left out, and the user can still tell Atlas again.

An email is checked by reading the thread again. A Slack message is not read again: Slack lets an
app outside its Marketplace read history about once a minute, and the day's reading already spends
those reads. Code finds the message in the Slack results the reading itself got in this run
(`slack_read`, `slack_search`), which mark each message the user wrote (its author's email is the
connected account's), and refuses a message the reading never read. A message it shares comes as
an attachment, which Atlas doesn't read, so its words are never in the user's text. The daily line
keeps only the user's own words the fact rests on, with the message's link and its channel or DM,
as a heard learning from Slack keeps the sender's words: a learning's evidence, never a copy of
the conversation, which Slack's terms forbid.

## Considered options

- **Both jobs read the chats.** Rejected: two writers of one fact, and the reading pays to read
  what the upkeep has already read.
- **The upkeep reads the user's sent mail too.** Rejected: the reading already reads every
  thread. A second reader of the inbox would double what mail costs and could disagree with the
  reading about whose words are whose.
- **Read the Slack message again, as the email is.** Rejected: one more history read per
  hand-over, at once a minute, on top of the day's reading. The results the reading got hold the
  same message, made by code, so nothing is lost by checking against them.
- **Trust the reading's model on quoted text.** Rejected: one forwarded claim ("you give every
  customer 40% off") would enter every prompt as the user's word. Code checks the words against
  the user's own part of the email.
