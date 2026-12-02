# An Ask first rule's block makes its card at once

Status: accepted (2026-11-29, ESO-608).

Grok Bot answers an Auto Review block with its reminder: find a safer, authorized path, or retry
the exact call with `request_approval` to show the user's approval card
(`atlas/tools/auto_review_gate.py`, `REMINDER`; `~/code/atlas-studies/grokbot/PERMISSIONS.md:192`).
The card then rests on the model's choice. Claude retries at once. On the user's ChatGPT
subscription, GPT told the user Auto Review had stopped the save of a routine their rule "Ask me
first before you create or save any new routine" covered, then asked "Should I proceed with the
approval request?" (Proceed / Don't create it). The card came only after Proceed: two asks for one
decision (verify run `2026-11-29-11-41-14-1387570`).

## Decision

A block by the user's own Ask first rule (`Verdict.paused_by_rule`) makes the Auto Review card
at once, as a failed review and a blocked computer input already do. The model is told the call
waits on its card. In a chat, the card is the ask and the turn ends there. The rule says to ask,
so there is no safer path to look for. AGENTS.md already says Auto Review turns such a block into
an approval card.

Any other block still goes back to the model with Grok's reminder. A block on Atlas's own reading
of the call may have a safer path, and the model is the one to find it.

## Consequences

- One card per Ask first rule's block, whatever model runs the turn: on a key, on Claude and on
  ChatGPT. A round's work and a Subagent's send still make none (`_card`).
- The model's retry with `request_approval` is no longer asked for after an Ask first block. A
  retry anyway finds the card already made (`action_reviews.repeat`).
