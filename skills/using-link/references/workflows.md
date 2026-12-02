# Link task procedures

## Inspect wallet eligibility

Use ListFinanceActions app=link and supported wallet reads to establish actual account and purchase
eligibility. A source bridge or skill does not supply an authenticated wallet.

## Buy through the retained workflow

Use RequestCardPurchase for the exact merchant, amount, currency and supported purchase inputs. Keep its
review and purchase identity; the managed workflow owns payment and follow-through.

## Track completion

Read the retained purchase/status rather than issuing a second checkout. Separate pending,
approved, paid, failed and uncertain outcomes and preserve authoritative evidence.
