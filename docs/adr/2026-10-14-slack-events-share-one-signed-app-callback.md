# Slack events share one signed app callback

Slack's Events API has one request URL per app, while Atlas keeps one engine per rep. The
gateway verifies the app's v0 signature and freshness before using protected workspace/channel
routing metadata to fan out to covered Profile connections; each Profile verifies the signature,
its own binding and current read permission again. It holds only the callback verification
secret in a dedicated optional gateway secrets file, never Profile homes or OAuth/API keys.
Delivery is bounded; only a 5xx or unreachable Profile makes Slack retry, a Profile's 4xx
refusal is not retried, and successful Profiles deduplicate another Profile's retry.
Source identifiers are captured durably before model work, and actual current conversations
are reread before Open items. Provider envelopes may add irrelevant fields, which are ignored
without becoming routing or execution authority; Atlas acknowledgements remain strict contracts.
