# New source observations fence action reviews

An event-derived draft can wait while its originating source changes. Checking only the rep's
directions and Stop would still permit an obsolete confirmation after a verified cancellation.

Bind each action review to its originating verified source, connected account and resource,
including helpers and follow-ups on the owning execution. A later distinct verified observation
of that exact resource invalidates the pending or in-flight review. Check this durable fence
before accepting a decision and before dispatch or provider retries. The rep must dismiss the
old draft and have Atlas recheck before approving a fresh payload. An uncertain in-flight effect
still requires reconciliation rather than a blind retry.

This deliberately treats a later same-resource observation conservatively: the store cannot
prove whether its contents materially affect the draft. Duplicate deliveries and observations
of another resource/account do not invalidate it. No source contents are copied into the guard,
and an observation grants no action authority. Existing pending reviews acquire source bindings
during migration. Provider-specific live revision/read-back guards remain applicable; this
fence does not establish freshness for changes Atlas has not observed.

Each distinct receipt advances a durable observation sequence, independent of timestamps and
retention pruning. Pin the task's sequence before asynchronous context preparation or model
execution, and bind a late-created review against that sequence as well as subsequent receipts.
A change while the model or source read is in flight must not escape because no card existed yet.
Helpers inherit their parent's snapshot; all continuations on the owning execution, including
selected workflows behind a workflow-choice card, retain its source identities. A new explicit
rep follow-up pins before its retained evidence is read. Restart alone never refreshes a snapshot.
A genuine fresh event-source read may advance the task's snapshot so dismissal and rechecking can
produce a current draft; already saved cards retain their original invalidation.

Upgrade assigns sequence order from retained observation row order and conservatively checks
each legacy review against its originating resource's observations. Legacy tasks keep that
per-resource fallback until an actual fresh source read. Equal occurrence or receipt timestamps
cannot erase ordering, while duplicate receipts and other resources remain harmless. No source
contents or model-selected revision can alter these checkpoints.

Source ownership is captured as minimal task/resource identities when an observation is assigned,
before temporary receipt pruning can run. A separate per-resource latest-sequence watermark
survives pruning, so neither deleting an originating receipt nor deleting a newer receipt can
remove or roll back a continuation's fence. These tables retain no source bodies or full receipt
history. Upgrade backfills both from retained rows. An event family whose originating identity
was already lost before upgrade refuses saved and newly prepared reviews and asks for a new
source-specific request; ordinary legacy chat and routine reviews remain compatible.
