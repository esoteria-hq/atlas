---
name: using-atlas-mailboxes
description: "When the user wants Atlas to buy sending mailboxes for a campaign, asks whether they are ready to send or when they end, or wants to renew them ('get 3 mailboxes for this campaign', 'renew my mailboxes'), read this before you quote or launch."
requires_tools: [ProposeSalesQuote, ProposeMailboxRenewal]
---

# Using Atlas mailboxes

1. Atlas mailboxes are sending mailboxes Atlas buys in the user's name on a Sales quote, with their domains, for the months the user pays for. ProposeSalesQuote's `mailboxes` gives how many and for how many months, as the user said or as Atlas chose; the card's 1, 3 or 12 months, or any number in words, change the months. Where they aren't offered for this user, ProposeSalesQuote says so and quotes none.
2. Pay and start buys them at once. A campaign quote whose `sending` names no mailbox sends from the mailboxes it buys; one buying none sends from those the user already has that haven't ended.
3. Plan that campaign with UpdateCampaign naming no sender, and launch it with LaunchCampaign. Bought is not ready: nothing is made or sent until every one is ready, and the task waits meanwhile, carrying on by itself once they are.
4. Replies, bounces and stop-on-reply come through CheckCampaignMailbox, as for any campaign. Atlas mailboxes are Atlas's own, never one of the user's connectors.
5. A week before they end, Atlas posts a renewal quote in the chat that bought them (or, that chat deleted, a chat of their own), where the user renews them for the months they choose. Until they end, ProposeMailboxRenewal proposes a fresh renewal quote whenever the user asks to renew and none is waiting, such as after they dismissed one or its Pay failed; with one waiting, the user renews on that card. `mailboxes` on ProposeSalesQuote buys new ones and never renews. Unrenewed, they end on their date and the campaigns sending from them pause.
