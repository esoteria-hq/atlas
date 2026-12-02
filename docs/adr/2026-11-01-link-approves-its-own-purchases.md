# Link approves its own purchases

A purchase paid from the user's Link wallet takes no Atlas passkey. Link asks the user to Allow or
Deny every spend request on their phone, and Atlas follows that answer
(`atlas/approvals/link_purchases.py`); an Approve in Atlas is refused, and the card names Link
(`atlas/approvals/approval_authority.py`). Link's own approval stands in for Atlas's passkey: it
is the user's deliberate yes on a device they hold, for exactly that merchant and amount, and Link
mints the one-time card only after it. Every other card that spends money or
credits (a Ramp purchase, a credit spend, a Sales quote's Pay, a Finance card that moves money)
still takes Approve plus the passkey (`atlas/approvals/spend_approval.py`). This narrows
`.scratch/approvals-auto-review/issues/11-purchases-need-a-passkey.md`, which listed "a Link or
Ramp payment", and the floor in `2026-10-29-auto-review-checks-actions-under-a-code-floor.md`.

**Considered Options**

- **Also ask for Atlas's passkey before the spend request goes to Link.** Rejected: the user would
  approve one purchase twice, on two devices, and Link's yes is the one that releases the card.
