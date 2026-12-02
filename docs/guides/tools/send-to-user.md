# SendToUser, the Status line and info cards

How a chat speaks: SendToUser and what it carries, ReadTrail, SetStatus, ReactToMessage, info cards shown by id, ShowInfoCards and the guidance for a chat's questions. Moved from `atlas/tools/AGENTS.md`.

`SendToUser` (`send_to_user.py`, read by `sent_message.read_sent`, which the harness and the
history share through the registry) is a chat's only way to speak: `type` text or attachment,
`content`, `images` and `url`/`alt` (a `file://` cloud computer path, published as it is sent;
the id of a file Atlas made, one a helper of the same task family made handed to the chat as it
is sent, `published_files.hand_over`, so its card is the message's; or a Mac tool's path, never
uploaded but looked for on that Mac as it is sent, as Grok Bot reads each attachment at send
(`sent_mac_files`: a file in a Mac coding job's folder, however the home folder is spelled,
through the job itself, `coding.status`'s saved screenshots and recordings, whatever Files is
switched to; any other by listing its folder through Files, `files.list`, never read, so a file
only in iCloud isn't downloaded, but for a folder too big to list whole, read for 15 seconds at
most): a path that isn't there, or no Mac to ask, refuses the send in plain words naming it,
and a `file://` URL or a path under the Mac's real home goes as the Mac spells it, `~/…`, which
the chat's file tile opens; the result's `mac_paths` says so and `sent_message.as_sent` reads
it), `coding_jobs` (coding job ids whose cards show under its words, Grok Bot's
`cursor-agent` card, on a text message or a file sent alone; only jobs the chat launched or
watches; `coding_job_cards.py`; a send also shows the card of each job a CodingAgent call in its
own model step names by `job_id` and each its turn worked on, decided by the calls, never the
words, and its result lists every job it showed, which the live message and the history read,
`sent_message.as_sent`; a message that names a job of the chat by its title, or talks
about "the coding job", or about "the job" in a turn that called CodingAgent or heard how a job
ended, is refused until it lists one, and one holding a job's id or its folder (a Mac job's
`/private/tmp/atlas-…` among them) is refused, so a job is called by its title and where its
work is goes in words: `coding_job_mentions.py`, whose `job_words_refused` the harness also asks of words
a turn ends on without a send), `cards` (the ids of info cards a tool gave this turn or the chat's last 12, at most 5, text only and never
with a voice memo; `info_card_ids.py`), `voice_memo` (Grok Bot's: words alone, spoken when the
user plays it, refused with
images; an audio file after a memo in the same turn is refused,
`docs/adr/2026-11-04-atlas-speaks-voice-memos-with-deepgram-aura-2.md`), `end_turn`. A file made
in other work is refused. With no cloud computer a `file://` path is refused saying there is none
and to attach a file Atlas made by its id. A helper's working files (task toolset `child`) stay
out of What Atlas did until handed over (issue 57). Each file a send carries is recorded as sent
(`published_files.mark_sent`), so What Atlas did lists it as finished and leaves out the working
copies its task made on the way (issue 76). Words that point at a card (a card or button below
or above, "connecting Gmail below", "here's a card you can edit", "I've put it up as a card", "your
draft card", "when you approve") are refused, nothing sent, unless a call of the turn made a card
or one of the chat's approval or Connect cards waits; words about cards in general ("a draft card
is…") or about a card that couldn't be made ("it can't sit as a card yet") pass. The same words
are refused the other way while an approval or money card the turn raised still waits
(`card_claims.holds_the_turn`, the turn lock `auto_review_gate.locked` reads too): the card is the
whole ask and nothing is said about it while it waits, as Grok Bot's pauses its run
(`CARD_SPEAKS_FOR_ITSELF`; ticket 33: "waits on your OK to run" went out under a held launch).
`PublishResultCard` refuses the same words unless an approval or question of its work waits
(`card_claims.py`, `docs/adr/2026-11-07-words-about-a-card-need-a-card.md`). This check is
Atlas's own: Grok Bot checks a message's words only against the cards it lists by id. A text
message of 30 words or more that is 80% the same, word for word, as one sent since the user's
last message is refused, nothing sent (`send_to_user.REPEATED`): a deck's outline went twice in
one turn, a few words changed; a short update may look like the one before it and still go,
but never with the same words (case and punctuation aside): "Laying out the three slides now"
went twice in one deck run.
`ReadTrail` (`trail_read.py`, in the
chat's catalog) reads What Atlas did for a period of days (`store.trail_kept`, the records the
page lists): what went out, to whom, on whose say-so, with no card or not. It is in the chat toolset alone (never a
routine's: `NEEDS_THE_USER_THERE`) and no Subagent gets it
(`docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md`). `SetStatus` (`set_status.py`,
read by `status_line.read_status`) sets the Status line beside the orb, one third-person phrase;
when Atlas set none, a step fills it with a phrase for its kind of work (`status_line`: every
tool is its namespace's kind, `status_line.kind_of_namespace`, unless it declares its own where it
registers, `register(status="searching_web")`, read by `registry.status_kind`; SendToUser,
SetStatus and ReactToMessage declare `"speaking"`, which leaves the line as it is). Both go
with SendToUser wherever it goes (`toolsets.TALKS_IN_CHAT`), as does `ReactToMessage`
(`react_to_message.py`, Grok Bot's schema and description): one emoji on the user's message at a
`[t<id>u]` address (`store.reactions`), the same emoji again takes it off, Atlas's own message is
refused, and `end_turn` makes a reaction added the whole reply (one taken off ends nothing,
and its result says so).

- `info_card_ids.py`: info cards shown by id, Grok Bot's render cards
  (`docs/adr/2026-11-07-info-cards-show-by-id.md`). In a run that talks through SendToUser,
  `SearchHackerNews`, `ListHackerNewsStories`, `SearchReddit`, `ListSubredditPosts` and `ReadFeed`
  give each story a headline card (title, source, its page, when published; no `why`) through
  `offer_headlines`: the item carries the id (`card`, five characters from 0-9A-Z, kept in
  `store.info_card_ids`) and the result says how to show it (`NEXT_STEP`). SendToUser's `cards`
  lists up to 5; `chosen` refuses an id no call gave on this turn (its run resumed by a
  Subagent's report included) or the chat's last `RESTORE_TURNS` (12, Grok Bot's flight-card
  restore) turns, or a card already shown,
  `restates` a lead that repeats a card's line, links its page, names it on a list line or names
  three or more of the cards, each in Grok Bot's words, and nothing is sent. The harness writes a
  message that showed cards as its lead, a blank line and each card's line
  (`sent_message.with_cards`, `cards_at` where the lines start).

- `info_cards.py`: `ShowInfoCards {cards}`, chat only (a routine run reports on its result card
  and has none), a product or shipment Atlas found as info cards under its reply (GLOSSARY: Info
  card): 1 to 10, each a `product` (name, price as the page
  shows it, seller, url, optional `rating` out of 5 and `availability`) or a `shipment` (item,
  carrier, status, the tracking page's url, optional `arrival`). Every `url` must be an http or
  https address with a host; any other, or any card the model refuses, refuses the whole call and
  shows nothing. Nothing to approve and nothing stored beside the call: a call that worked is its
  cards, read back from its arguments (`cards_shown`) for its `tool.complete` and the stored reply
  (`api/history.py`), as `ask_user`'s questions are. No picture: the desktop never loads one
  from the web, and the engine fetches none for a product. Its description has the model take
  every field from what it read and keep its words short when the cards carry the detail. A
  headline is refused, pointing to the card id the tool that found the story gave; an older
  chat's headline cards are still read back (`cards_shown`).

Ordinary-chat question guidance groups focused refinements according to the task without a numerical prompt target. The existing question-card schema and validation remain authoritative for each tool call. Optional questions continue independent work.

Chat question descriptions ask for decision-changing refinements early while independent preparation continues. `AskToConnect` guidance requires an unfinished requested deliverable that needs the missing account; optional improvements do not make a fulfilled answer wait. Its actual connection, account, scope and stopping contracts are unchanged.
