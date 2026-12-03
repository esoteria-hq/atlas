# Chat cards carry the chat on

Status: accepted; supersedes `2026-10-09-proposing-never-blocks-a-run.md` for chat cards only.

A card Atlas raises in a chat now carries the chat on once the user decides it. Until now a chat turn never
waited on its cards: a card's outcome reached the model only with the user's next message, and a
click on a chat card got no reply. The user wanted a click in chat to carry the conversation on,
while the cards Atlas's own proactive work puts on Home and Approvals stay
as they are: waiting until a button is pressed, and getting no reply when one is.

A chat card keeps Atlas's one card record, which the chat shows as part of its conversation and
every device follows; the card says `place: "chat"` and never appears on Approvals. How a chat card holds
Atlas's turn depends on its family. A draft card (email, Slack, invite, text, website send) lets the
turn carry on, and its Send is done by code, which then wakes Atlas with what went out. An approval
card (every held action) keeps its tool call waiting, and the user's Deny, Always allow or Allow
once becomes that call's result. A question, money card, Take over or "Did this go through?" ends
the turn, and the answer starts the next one. Dismissing never wakes Atlas; it is told once on its
next turn. An approval card waits as long as the user's own turn does, expires after 30 minutes
when raised with nobody waiting, is cancelled by the user's next message, and is raised again after
a restart.

**Considered Options**

- **Keep reporting outcomes with the next message.** Rejected: a click in chat went unanswered, and
  work that depended on the card had to wait for the user to type.
- **Make every card, Approvals included, work this way.** Rejected: Atlas cards come from work
  nobody is waiting on, so a wake, a reply and a 30-minute expiry would only lose them.
- **Refile each chat card inside the chat's messages.** Rejected: the user sees
  the same card and state either way, while send-once, revisions, checked sends and passkeys all
  sit on Atlas's one card record, and moving the state alone would split one record into two.

**Consequences**

- Four more rules hold: a typed "send it" decides the card, a
  send that didn't confirm is looked for and then asked about, a newer reply replaces the older
  card, and a decision binds the version the user saw.
- The floor and the passkey are unchanged: no wake, rule or spoken yes lifts them.

## Amended 2026-11-02: no Not now in chat; Always allow next time

A chat card has no Not now: the user's next message already cancels a waiting card, and setting
one aside until morning means nothing in a conversation. Home and Approvals keep Not now. An
expired chat card whose Auto Review block carried a rule offers Always allow next time, which
saves the rule to Allow automatically without running the action or waking Atlas
(`2026-11-02-cards-take-one-layout-in-atlas-look.md`).

## Amended 2026-11-03: an "Add rule?" card is the whole ask

An "Add rule?" card (`ProposeRuleChange`) ends Atlas's turn, and Atlas writes nothing
about it: the card shows the sentence and its list, and words beside it only went stale once the
user pressed it ("press Add rule" stayed above a saved rule). Unlike a draft's dismissal, its no
wakes Atlas too, as an approval card's Deny does: Add rule (or Update rule, Remove rule) and Not now
each start a hidden turn in that chat, told what the press did to the user's rules, and Atlas
confirms it in a line, as after a draft's Send (`api/chat_wakes.py`,
`harness/card_wakes.after_rule_change`). Its decline reads Not now;
it dismisses the card and never sets it aside. The card stays click-only
(`docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md`): a spoken approve is still
refused, so only the click wakes Atlas.
