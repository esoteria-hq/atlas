# Twilio SMS workflows

## Connect a number

Use the owning AC Account SID, SK API Key SID and matching API Key Secret. Atlas checks
the selected phone number belongs to that account and has SMS capability. Provide the
account Auth Token separately for callback verification; it is not the API Key Secret.
If either credential is refused, reconnect with matching account credentials. US1 only
is supported in this connector. Replacing account, key identity or number requires a
new verified connection.

For inbound delivery, copy Atlas's configured callback URL into the number's incoming
SMS webhook setting using POST and the legacy account Auth Token signing protocol.
This setup change is outside ordinary chat operations. Atlas acknowledges accepted
callbacks with empty TwiML and does not reply automatically. Do not infer inbound
monitoring merely because the API key connected.

## Read a conversation and reply

Read sent messages with `list_messages`, inbound messages with `list_received_messages`,
then fetch the relevant message SID. Preserve source times, direction and sender.
Each direction is a separate page query bound to the selected phone number. Follow
documented paging values using the same filters and explain missing history or limits.

Prepare the exact recipient and SMS text, then call `send_message` for review. The
connected sender and callback remain trusted transport fields. Read returned status
and SID; SMS segmentation and account/carrier requirements can affect costs and delivery.
Do not silently turn an SMS into WhatsApp or buy a number to resolve sending failures.

## Investigate status and callback evidence

Use the exact SID to read authoritative message status. Distinguish queued/accepted,
sending, sent, delivered, undelivered and failed. Inspect error codes when present.
Read `ListMessagingEvents` with `provider: twilio`, the intended `connection` and known
`message_id` for durable evidence and effective delivery status. Signed callbacks can
arrive late or repeatedly; an older sent event
does not undo a delivery confirmation. A callback URL alone is not authentication.
Atlas verifies the exact registered URL and the full form body with the account Auth
Token, and matches the account/number before storing evidence.

Respect 429 delays. A 401 needs reconnecting; a 403 can mean restricted-key or messaging
permissions. A timed-out create is uncertain and has no verified provider idempotency
guarantee. Avoid a blind second send. Loading these instructions grants no tool, account,
recipient or routine access beyond the run's inherited restrictions.

## Source workflow scope

The recovered Twilio account/security/numbers/messaging/webhook/reliability guides inform
these original Atlas SMS instructions. The other recovered product guides do not create
working Voice, Verify, Studio, SendGrid, media or WhatsApp capabilities. No local CLI or
helper script is needed to execute the fixed SMS REST operations.
