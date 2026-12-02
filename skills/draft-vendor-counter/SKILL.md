---
name: draft-vendor-counter
description: "Draft the renegotiation email or Slack note to a vendor: comparison table first, then the note in the operator's voice. Draft only, never sends."
---

# Draft a vendor counter

## Before drafting
Confirm the vendor row has a Focus, a Why, and a savings range with basis. If not, run the `score-savings-opportunity` skill first.

## Structure
1. Lead with the commercial ask in one line.
2. Summary comparison table: current terms vs the option on the table vs our proposal.
3. The draft note.

## Voice rules (apply all)
- Conversational and abbreviated. Firm, not heavy-handed.
- Long-standing partners: friendly and collaborative, acknowledge the relationship in one clause, no bare imperatives.
- Email opens "Hi <name>," on its own line, blank line, then body. No em dash or hyphen after the greeting.
- Identify the sender as part of the operations team.
- Sign-off is "Best, <First name>" only. No email address in the signature.
- Never cite quote IDs or quote numbers. No "we've been through [quote] with finance."
- Slack notes to vendors use normal Slack form ("Hey <name>, ..." on one line), not the email greeting.
- One email only. No agent fingerprint.

## Send gate
This skill produces a draft. Sending it anywhere, including to a colleague for review, is a send: when the operator asks for it, DraftExternalMessage puts that exact message on its review card, and it goes only from there. If unsure whether they asked, it is not a go.

## Output
The table, the draft, and a one-line note on what evidence backs the ask.
