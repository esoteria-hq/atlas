# A spoken yes needs a lit card and, the first three times per kind, a confirm

Akash settled V7 with "Yes, that's it" on the rule read back to him (PR #304, V7). It refines his
ruling N6, that a spoken yes asks to confirm first: the confirm now applies only the first three
times per kind of action.

1. **Lit cards only.** A spoken approve or dismiss acts only on a card the user asked for: in the
   window, the card lit as they arrived or one they opened (Tab and a spoken "next" count as
   opened); in the capsule, the card that same press just drafted. Any other card needs a click.
2. **The first three per kind are confirmed.** The first three accepted spoken approvals of a kind
   of action (the card's `kind`) ask a short question ("Send it to Priya?") and wait 30 seconds on
   the engine's clock for a second spoken yes; anything else, or silence, drops it. From then on a
   spoken yes on a lit card of that kind acts at once.
3. **Never changed.** A click or a typed "send it" is never delayed, confirmed or counted. A
   purchase, or any other click-only card, is never decided by voice.

The engine holds the rule. `approval.decide` takes `lit` (`arrival`, `opened`, `drafted`) and
`confirm_id`. The first spoken yes is refused with `NEEDS_A_CONFIRM` (4015), whose data carries
the question and a single-use confirm id; the second sends that id. The id is bound to the card,
its content revision, the effect it would carry out and the lit claim, so changed words need a
fresh yes, and an expired, used or mismatched id is refused with no new one. "Drafted" is checked:
the card must have been made by its Compose session's latest run. "Arrival" and "opened" are the
desktop's word, since the engine cannot see the window; the accepted decision keeps it beside
`decided_by` (`approvals.decided_lit`). The count is one per profile per kind, shared by the window
and the capsule. It goes up when a confirmed spoken yes is accepted, whatever the provider then
answers, never resets, survives a restart and Forget everything. The confirm's use, the count and
the decision's receipt are written in the decision's own transaction, before its send is started,
so a failed write starts nothing. Each card says whether its next spoken yes will ask
(`spoken_confirm`), which the desktop reads to ask without a round trip; the engine decides all
the same.

A desktop that sends no `lit` is the one switch, `SPOKEN_NEEDS_LIT`. While it was off, such a
spoken decide worked as it did before this rule (no lit check, no confirm, no count). V7b turned it
on once every desktop on main sent `lit`: a spoken approve or dismiss without one, as an older
desktop sends it, needs a click.

Counting on the desktop would split the rule between the capsule and the window and lose it on a
restart. A separate confirm call would add a round trip and a second decision identity; the
refusal's data keeps one `approval.decide` and its replay receipt, with `lit` and `confirm_id`
left out of the decision's fingerprint so the second yes is the same decision.

A send its lost connection turned back (`2026-11-15-a-send-its-lost-connection-turned-back-waits-again.md`)
waits for a fresh yes: its spoken one is spent, its lit claim cleared, and a fresh spoken yes is
asked about again while its kind is under three.

Speech must not reach a send another way. A spoken "send it" forwarded into a chat, a page or a
meeting, a Compose press, or a spoken answer to Atlas's question could otherwise become the typed
"send it" that counts as pressing Send, skipping both the lit rule and the confirm. Each
authenticated direction now keeps whether it was typed or spoken (`task_authority.input_kind`,
set at the API, never read from the model's text); only a later typed direction makes a typed
yes, and a direction kept before this (an old row or snapshot) counts as spoken. A typed yes must
also send exactly the shown draft: a changed send, or a draft and its send in one turn, is shown
for review instead, unless the user's Allow rule, Always allow or Drafts off lets it go. This
follows Grok Bot
(`~/code/atlas-studies/grokbot/updates-2026-11-13/areas/08-email-slack/prompts/05-draft-external-message.md:13`):

> If they ask for any change, even in the same message as "send", draft a new card with it and
> wait for them to send that one.
