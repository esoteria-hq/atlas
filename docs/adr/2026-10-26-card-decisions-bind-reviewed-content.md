# Card decisions bind reviewed content

A card decision names the exact content revision the user reviewed, while a separate state revision orders updates. We keep the existing card templates and provider execution paths; atomic version checks and a durable decision receipt prevent a stale screen or a lost acknowledgement from approving different content or admitting the same operation twice. Older clients without a revision may act only on revision one, rather than silently approving the latest unseen revision; slow rewrites also compare the revision they began with.

New chat direction preserves independent waiting drafts. Existing task/source authority fences still run before approval and dispatch, so preserving a draft never renews permission whose circumstances changed. Explicit Stop, dismissal and replacement remain withdrawal paths. A later confirmed outcome clears the earlier model-report marker, so a previously unknown action can be reported as confirmed without another send.

(Replaced: `docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md` retired the
5-second Undo on approval cards.) The five-second Undo remains a window-local hold in this change. Closing Atlas before it expires cancels that hold; after the engine acknowledges a decision, its existing durable action/reconciliation machinery owns execution. Engine-owned countdowns, cross-device draft synchronization and provider-confirmation timestamps remain separate work.
