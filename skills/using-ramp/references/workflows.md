# Ramp task procedures

## Analyze spend or obligations

Discover the supported expense, card, bill or procurement reads for the account and period.
Preserve native IDs, approval state, amount and currency rather than using only a summary total.

## Prepare a supported change or purchase

Inspect the exact finance operation and requested target, then use ProposeFinanceChange or RequestCardPurchase
as appropriate. Their retained review/receipt owns the effect; an upstream Ramp CLI recipe is
not a new Atlas operation.

## Verify requirements

Read supported resulting transaction/bill/receipt state and identify remaining requirements.
Account enrollment, travel booking and arbitrary browser automation remain unavailable unless an
actual offered operation and its execution path support them.
