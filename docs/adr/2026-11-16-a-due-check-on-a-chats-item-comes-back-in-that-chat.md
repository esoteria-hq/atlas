# A due check on a chat's item comes back in that chat

Status: accepted (2026-11-16). Amends
[A due Next check starts a Wake-up](2026-11-15-a-due-next-check-starts-a-wake-up.md) (a check on
an item the user's chat opened starts a turn in that chat, not a Wake-up),
[Background work reports to a Coordinator](2026-10-31-background-work-reports-to-a-coordinator.md)
("nothing about the routine's runs comes back to it" still holds for routines; an Open item a
chat opened does come back) and
[Proactive communication uses cards](2026-10-14-proactive-communication-belongs-to-the-owning-card.md)
("ordinary chat remains its own conversation": it does, and its own unfinished work is part of
it). Spec: `.scratch/chat-comebacks/spec.md`.

Where Atlas's follow-up lands is decided by who started the work, not by whether the user is
silent. Silence only decides when.

- **The user started it in a chat and it isn't finished:** it comes back to that chat. When the
  Next check of an Open item that chat opened comes due, Atlas takes a turn of its own there, a
  **Comeback**. It does the private work it offered, looks again at what could have changed, and
  speaks only when something changed, its recommendation changed, a deadline is close, or once to
  ask for the decision that is still the user's. Anything it prepares that needs the user (a
  draft, an approval, a payment) is a card in that chat.
- **Atlas started it itself** (an app's change, the Round, a routine's run): its card lands on
  Needs you or Home, as before.

Why: the user who was choosing a hotel in a chat and stopped answering looks for the next word
there. A card on Needs you has to restate the whole conversation, and its answer ("yes, book it")
has to continue that chat's work anyway. Before this, a due check on such an item brought a card
to Needs you from a fresh session that had none of the chat's context, and Atlas was told never
to repeat an ask, so a decision the user had only left for later was never raised again where it
was asked. Live example (the user's own, 2026-11-12): a messaging assistant asked "want me to
check the bigger review sites before you decide?", heard nothing, checked anyway the next day,
changed its pick, and that evening asked once more, adding that nothing would be booked without a
yes.

## Decisions inside it

- **Whose item it is, is already on the item.** `check_origin` is `task_continuation` and
  `check_continues_task_id` names a task whose session is one of the user's chats, by the chat
  list's own filter (`sessions.REPS_CHAT`: a brief's private chat session and a page's ask box are
  not among them). The first work to write the item decides it, so an item a Wake-up opened
  and the user later discussed stays Atlas's own. Compose, a page's or a meeting's ask box, a
  card's discussion and a routine's run are not chats: their items keep the Wake-up.
- **Same inbox row, another run.** The due check still writes its one Wake-up inbox row (source
  `atlas.check`, version `<item>:<check_at>`), so running twice starts one turn and the row's end
  stays visible. The row is admitted to a hidden turn of Atlas's own in the chat
  (`chat_wakes.own_turn`) instead of a Wake-up task. The check's item-side ends (a later Next
  check kept, a quiet end clearing it, a failure setting it again with backoff, the stuck card on
  a repeated failure) read the row's task, so they hold for both kinds of run. The row is no
  origin of the turn's cards: the item's next check firing is a timer, not a change to what a
  card was prepared from, so the next firing never makes a Comeback's draft stale. The row's end
  says what the turn left: `done, told: it said “…”`, `done, told: it left a card in its chat`
  (or both), or `done, nothing` for a silent one.
- **The wake names the item; the note carries the facts.** The hidden wake names only the Open
  item that came due, and the run's first Task note carries, once, what it knows (the item as a
  check reads it, when the user last wrote, the Comebacks since and their last words, the chat's
  other open items). An item that names no sources gets the chat's own newest reads named: a
  Comeback told only "none recorded" read nothing and stayed quiet (live re-drive 2026-11-16,
  P3), and one told to "re-read what this chat used" read one of two pages (2026-11-17,
  Turku). Recording those reads as the item's sources was not taken: a Rolodex read carries no
  source of its own, and an item's sources also decide its identity and which news finds it.
- **A decision left with the user is recorded before the reply.** The chat's turn that leaves a
  decision with the user opens or updates its item in that turn, before the reply, with a Next
  check and the Sources it would re-read (a Rolodex page or file as the model writes it, kind
  · id, which 11 of 14 chats did and had refused on 2026-11-17); a time the user gives ("on a call for 10 minutes")
  is that check, and a later decision gets its own item. In the live re-drive, 9 of 16 such
  chats opened no item, and a chat with no item is never come back to. An item belongs to the
  chat that wrote it first, so another chat reads it as another chat's and may close it at the
  user's word or note on it, but a write that changes what it is about is refused: Odense once
  rewrote Aarhus's item as its own, and its check still came back to Aarhus (2026-11-17).
- **It waits for a quiet chat.** While that chat has a turn that isn't finished (ready, running
  or paused on the user mid-run: a question, a sign-in), the check stays due and each pass looks
  again. A draft or approval card the user left undecided doesn't hold it: that card's turn has
  ended, the chat is quiet, and the card is the very thing a Comeback may remind them of once.
  Proactivity off holds it like every Wake-up. A row whose item was closed, paused or stopped, or
  whose Next check moved before the turn was picked up, is let go and the chat shows nothing. A
  Comeback that failed shows nothing in the chat either: nobody asked for that turn, and its
  retry or its stuck card carries the failure. When the user writes before a waiting Comeback is
  picked up, their turn goes first and the Comeback after it. The user's own cut (Ask it again,
  or an edit of an earlier message) drops a Comeback's turn like any other after it; one still
  waiting is let go and its check comes back after the user's turn.
- **One run per Open item holds here too.** The user's own turns are never held. A Comeback is
  Atlas's own work, so it waits for a run working its item and other own work waits for it.
- **Silence is allowed, and one reminder.** The turn owes no reply. Its note says how long ago
  the user last wrote and how many times Atlas has already written there on its own since (a
  silent Comeback only looked, so it uses up no reminder), and the chat's Proactivity section says
  to re-read the item's sources and do the checks it offered first, every time, and then to send
  nothing when it has already reminded once and nothing is new. The reply the user left
  unanswered is not that reminder: with none written on its own and the decision still theirs,
  it sends one. News may always be told, and a deadline's last hour is said once even after
  the reminder and even if a message gave the time, so the check before a deadline lands in
  that hour. The engine carries that rather than the model's arithmetic: once the item's
  Deadline is within the hour and no Comeback wrote within it, the note says so ("Its deadline
  is 03:15, 20 minutes from now: tell them once now."), and a Next check after a Deadline still
  ahead is refused while the move is the user's (Tartu reminded 63 minutes out, stayed silent 20
  minutes out and moved its check past the deadline, 2026-11-17). The item's check is set before it speaks, and it sends at most one message, with
  end_turn: true, never about its records: told to set the check last, Bergen sent its message
  without end_turn and then a second to end the turn, narrating its bookkeeping (2026-11-17).
  The reminder says nothing goes ahead without their yes; that they can drop it is the model's
  to add. A Comeback is never
  told "you didn't reply" (`undelivered_reply.for_news`). One that sent, reacted and carded
  nothing and ends on words is told once, in Grok Bot's stay-quiet wording, that nobody saw them,
  since they may be its news (P2's "One thing changed since my take, and it flips it…" reached
  nobody); after that, and after a message it sent, the words it ends on stay its own.
  The rule for cards ("never the same ask again") is unchanged: it governs Needs you, where a
  chat's item no longer lands. A hidden wake's reply that shows nothing (no words, no parts, no
  card one of its calls asked for) is left out of the chat's history, so a silent Comeback leaves
  no empty bubble. Nobody asked for a Comeback's turn, so its reply offers no Ask it again.
  A Comeback that shows something says it came later on Atlas's own: above its first
  message a hairline divider, `Atlas came back · <day and time>` (a weekday within the week, a
  date before it), and `Watching: <the item>` in the item's own words; under its last message
  `Next look <when>` while the item is open, followed and its check is ahead, on its newest
  Comeback in the chat that shows something alone, since an earlier one's next look has come
  and a silent one shows nothing. One Comeback that sends several messages is marked once, and
  one still at work shows no marks until it shows something. The history carries it on the reply (`comeback`: the item's id and words and its
  next check) from one read beside the hidden wakes it already looked up, and `session.resume`'s
  `inflight` says a run going is a Comeback's, with its reply's id, so a chat opened mid-run shows
  it as a reply of its own, never more of the question before it (as a join by position did,
  driven 2026-11-25). The item is words, not a link: no page shows an Open item yet.
  A Comeback that ended showing nothing (silent, failed or let go) is no activity in the chat:
  the chat list keeps its order and the chat's last activity and last reply (so the chat never
  turns bold for it), and the chat's mark and job read
  past it, so a card an earlier turn left waiting still marks the chat as needing the user. In
  the chat list a Comeback moves its chat only by what it shows (a message it sent, a card of its
  in play), whatever its status: its hidden wake and private steps never count, so a Comeback
  waiting for a place or at work leaves the list as it was. A Comeback's words are the chat's
  last reply only when sent, so the words of its own it ends on after a message never turn the
  chat bold again.
- **It notifies only when it speaks.** A Comeback that sends a message raises one notification
  that opens the chat. It is Atlas writing first, so it waits for the user's
  `writing_first.hours` and counts against the day's number. A silent Comeback raises none.
  The chat list moves the chat up when one speaks, without a reload: the engine names `chats` in
  `pages.changed` (`docs/adr/2026-11-10-the-engine-tells-the-desktop-what-changed.md`).
- **A deleted chat falls back.** With the chat gone there is nowhere to come back to, so the
  check starts its Wake-up and the card goes to Needs you. A chat deleted while its Comeback runs
  or waits hands the item's check back at once (not a failure, and not a Stop of the item), so the
  next pass starts the Wake-up, and the Comeback's row ends `dropped: its chat was deleted`.
- **Routines stay out.** A routine set up in a chat is a standing arrangement, not something the
  user was in the middle of. Its reports go where they go today.

## Considered options

- **A card on Needs you that links to the chat.** Rejected: two places for one decision, and the
  card still has to restate the conversation.
- **A separate table and pass for Comebacks, beside the inbox.** Rejected: a second record of one
  firing, and the check's ends (retry, stuck card, cleared Next check) would be written twice.
- **Decide by silence** (any chat quiet for N hours gets a nudge). Rejected: a timer on the chat
  has no idea what is unfinished in it. The item's Next check is the model's own answer to "when
  would I look again", and Grok Bot's pass works from the same kind of record ("open todos and
  promises in memory", `~/code/atlas-studies/grokbot/updates-2026-11-09/proactivity.md:37`).
- **Let the chat save a routine for its own follow-up.** Rejected: Grok Bot's Auto Review blocks
  that ("the model is inventing a standing automation on its own",
  `~/code/atlas-studies/grokbot/PROACTIVITY.md:313`), and a watch that ends is an Open item here
  (`one_watch`).
- **Allow unlimited reminders, or none.** Rejected: none loses the decision the user only left
  for later; more than one is nagging. News is never a reminder and may always be told.
