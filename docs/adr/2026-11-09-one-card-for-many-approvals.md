# One card for many approvals

Status: accepted (2026-11-09). Amends GLOSSARY: Card ("one thing each") for cards waiting on the
same yes.

When Atlas wants to take several actions of the same kind, each waiting on the user's yes (ten
follow-up emails from one account, five CRM changes Auto Review held), the user now gets one card
for them: a **card group**. Its heading counts them ("10 emails to send"), each action is a line
the user can open to read and decide on its own card, and one press of Send all (Allow all on
held actions) or Dismiss all (Deny all) decides every one still waiting.

What groups is read from each card's own fields, whenever it is shown or decided, and never
stored (`atlas/api/card_groups.py`): the same kind of card, in the same account, from the same chat
or piece of work (its session), and for a held action the same tool and effect (an Auto Review
card's tool, account, effect and site: the cards one Allow once already lets go together,
`auto_review_cards.allow_alike`). Every card the floor keeps stays a card of its own: a message
to more than 10 people or carrying a file or a private-file link, a website button that pays,
deletes or changes access, money and credits, deletes, access changes, raw Google and Microsoft
requests, campaigns and launches, and every click-only card. A card that changes into one the
floor keeps (the user adds an attachment) leaves its group at once.

The press is `approval.decide_all`: each card is decided as a pressed `approval.decide` decides
it, one after another, so every check a yes goes through (the version the user saw, the task's
authority, the floor, Drafts off and the user's rules) holds for each, the Trail records each
action as its own, and a card refused or no longer in the group stays waiting, named with why.
The group has no end of its own: each card keeps its own (a chat draft never expires, a card on
Needs you ends with the user's working day), and a group with one card still waiting (and none
on its way) is that card again. One press decides at most 50 cards, the contract's limit: a bigger
group's key says how many it decides ("Send all 50") and the rest wait for the next press. Its
keys are Send all on messages, website sends and calendar changes, and Allow all on held actions,
beside Dismiss all or Deny all. A press sent again under its decision identity is answered as it
was the first time.

Why: Grok Bot's build of 9 Nov 2026 has it, behind `queuesApprovals` (the pinned feature "Queued
approvals", `auto_review_bulk_approvals`; gate `autoReviewBulkApprovals`, `chat.md:85`): "Calls to
the same tool stack on one card for the user to answer together"
(`~/code/atlas-studies/grokbot/updates-2026-11-09/background.md:118`); whether it is on for real
accounts is unknown (`chat.md:369`). Its resolve call gained
`apply_to_group` ("Allow all {count}", `platform.md:336`) and `group_request_ids`
(`background.md:120`). Atlas keeps one card record per action (each with its own revision,
send-once stamp and outcome), so the group is a way of showing and deciding those records, not a
new record that would hold them.

## Considered options

- **A group record made when the cards are, as Grok Bot's queue stacks them.** Rejected: Atlas's
  cards are already made one per action by many paths (draft tools, Auto Review, a Subagent's
  withdrawn draft, the round), so a group made at one of them would miss the rest, and a stored
  group must be kept true as cards are edited, withdrawn and redrafted. Read from the cards, it
  can't go stale.
- **Copy Grok Bot's `queueSmartModeApproval`, so a chat's held calls stop waiting one by one.**
  Not now: in Atlas, Allow once on a held action already lasts the turn, so the chat's later
  calls of the same tool, account and effect go with no card at all; the clicks the user meets
  are the draft cards, which never held the turn.
- **Group cards from different pieces of work** (every waiting email from one account).
  Rejected: each card carries the reason its own work gave, and Grok Bot stacks only one batch's
  calls; ten unrelated replies are ten decisions.
- **A spoken "approve all".** Rejected, as before (`desktop/src/renderer/app/needs/NeedsLine.tsx`):
  a spoken yes is one exact card at a time. `approval.decide_all` takes no `by`.

## Consequences

- Needs you, Home and the rail count a group once; a chat reply draws it where its first card was.
- A chat's Send all (or Allow all) wakes Atlas once, when every card the press decided has its
  final outcome, one Atlas couldn't confirm included (`group_presses`, `chat_wakes`): it is told
  the last card that wakes, and hears the others' outcomes on that turn as news, as it hears any
  decision made while it wasn't running. A card the user tries again while the press waits is
  waited for again, so Atlas hears how the new try went, not the failure it replaced
  (`formal/card_group_press` found the gap). The press is kept in the engine's memory, so one cut
  off by a restart is forgotten and its cards settle as any card does after one.
- Outside the window (the menu bar, a notification) a group is one line with no yes, which opens
  it, and one notice rings for it; a spoken yes lands only on a card the user opened.
- The floor is unchanged: no group, rule or press lifts it, and a card it keeps is never one press
  away with others.
- A wider group (across pieces of work, or Grok Bot's 24-hour queued cards) would need a stored
  group and is left for later.
