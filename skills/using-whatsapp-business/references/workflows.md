# Setup and delivery

1. Connect a system-user token to the selected WABA and phone. Supply a dedicated Meta app's
   App ID and App Secret; it must already be subscribed to the WABA. Atlas verifies these with
   reads and stores secondary credentials privately.
2. Copy the returned callback URL and one-time verification token into that app's WhatsApp
   webhook configuration, subscribe to messages and verify the challenge. A Meta app has one
   webhook destination: use a dedicated app so another phone's integration is not replaced.
   If Atlas reports routing unavailable, ask the operator to configure public routing and reconnect.
3. Send a real inbound test message from the intended recipient. Read `ListMessagingEvents` on the
   exact connection to confirm receipt. Connecting alone does not prove callback delivery.
4. Read approved templates with `list_templates` and bounded limit/after arguments. Continue
   using the returned cursor through the same operation. Credentials stay with Atlas's fixed
   Graph API transport; never call a returned next URL.
5. Prepare the exact recipient/text or template snapshot for review. After approval, retain
   the accepted message ID. Read signed status evidence to distinguish accepted, sent,
   delivered, read and failed. Late status callbacks cannot regress a delivered/read result.

Supported: one WABA/phone per connection, Graph v26.0, ordinary text and approved text-only
numbered-parameter templates. This does not expose media uploads, template administration,
phone management, billing, bulk campaigns or historical personal-chat access. Connection
removal rejects further callbacks; reconnect creates a fresh opaque callback route.
