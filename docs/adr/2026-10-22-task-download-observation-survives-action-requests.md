# Task download observation survives action requests

Browser-use's click wrapper can wait30 seconds for a file, longer than Atlas's bounded action.
Returning an HTTP timeout then makes the engine reconcile an uncertain click before it can
observe the transfer. Atlas preserves the pinned SDK click implementation and caps only its
post-click completion wait at0.25 seconds; a task-owned observer records progress independently.

The observer uses its own CDP connection. cdp-use has one handler per event, so registering on
the driver's connection would replace SDK listeners. This additional connection costs a small
amount of task/browser capacity but keeps protocol ownership explicit and lets request-owned
input be cancelled without abandoning transfer observation. Both transports close during
browser cleanup; repeated cancellation cannot leave replacement resources behind.

Opaque Chrome GUIDs identify transfers; allowAndName keeps bytes bound to those identities.
Completed files receive exclusive UTF8-byte-bounded final names. A bounded private durable
ledger retains progress, completion, failure and uncertainty. Status reads validate artifact
ownership without allocating a browser or claiming execution. Restart marks unconfirmed
transfers unknown and never restarts them. Task/control generations fence callbacks; new
private Take over downloads are omitted, and changing ownership prevents late certification.

A completed file identifies retained bytes, not a successful workflow or a proven causal link
to the most recent click. Atlas must inspect file contents. Existing file transfer limits
remain in force; status obtains regular-file size without loading the entire file.
