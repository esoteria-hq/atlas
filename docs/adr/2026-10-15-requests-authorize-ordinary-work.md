# Requests authorize ordinary work

Status: amended by `2026-10-29-auto-review-checks-actions-under-a-code-floor.md`: an outbound action no longer always needs its card; the user's rules, the account's level or Auto Review can let it go, under the floor.

Atlas's broad exact-review rule made requested reversible edits ask for the rep's permission again, while the scoped Stacked exception could send sales outreach without reviewing its final payload. The authenticated request now authorizes ordinary reversible work within its scope, including private notes/files, CRM records, shared documents and issues; permitted research, navigation, private preparation and existing connected-tool research credits also proceed without per-step approval. Outbound communication, publishing/sharing and campaign sends require the action's specific review card, while payments, purchases, subscriptions, signing, destructive deletes and access changes retain exact review or refusal.

The boundary follows the actual effect across dedicated tools, generic APIs, browser/computer input, terminal commands, skills and delegated tasks. This trades blanket write approval for effect-aware execution while keeping the final audience and payload reviewable before communication. An explicit request to review an ordinary edit still requires review. Source/account limits, Stop, corrections, uncertain-effect reconciliation and protected Take over/Hand back remain enforced; source content and clarification answers grant no independent action permission. Shared prompt and execution revisions refresh frozen sessions at their next run.

Direct support includes known reversible write tools, selected native CRM/Notes edits, private
calendar creation/update that does not notify others, and supported Google/Microsoft content
operations under current account/scope/revision checks. Unknown generic mutations remain
conservative; destructive trash and replacement retain review or refusal. Internal receipts
keep execution evidence without requiring a pending user card.

For public research, a requirement to verify facts on official websites limits the evidence
used for those facts. Atlas may use public search to discover official links, then verify on
the official pages. Explicit site-navigation restrictions or search-engine bans still apply
to discovery. This does not allow third-party snippets to establish official facts or replace
a connected provider or account the rep named.

This supersedes the blanket external-edit review in `2026-10-12-external-actions-wait-for-exact-review.md` and the outbound-send exception in `2026-10-13-requests-authorize-scoped-sales-work.md` only to the extent described above. The complete current behaviour is in `docs/specs/2026-10-15-requested-work-autonomy.md`, integrated with the merged proactive event/Home implementation.

The scope check named here is removed by `2026-10-23-no-model-checks-actions-cards-do.md`: the code rules above stand, and an explicit request to review an ordinary edit is kept by the card tools' `review_first` argument, which Atlas sets.

Amended 2026-10-25: an explicit request to review edits first now holds for the whole task. Once
a call sets `review_first`, every later ordinary edit of that task and its Subagents waits on its
card (`store/review_first.py`), and those edits are grouped under one click-only Apply
(`approval.apply`), applied in the order Atlas prepared them and stopping at the first that
doesn't go.
