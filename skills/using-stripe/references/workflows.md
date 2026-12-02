# Stripe task procedures

## Review billing

Discover the supported customer, invoice, subscription or payment read and resolve Stripe object
IDs. State account, period and currency and distinguish invoice/payment status from booked
revenue.

## Prepare a supported change

Read current state and exact amount/currency before a ProposeFinanceChange. Preserve its
idempotency/review receipt and provider approval state; an approval_required response is not a
completed refund or cancellation.

## Respect product boundaries

Ordinary connected account work does not need Stripe developer CLI setup. Money transfers,
account administration and source skills for unrelated developer products are not added to Atlas
finance operations.
