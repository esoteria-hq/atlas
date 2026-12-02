# Business source observation

Status: retired 2026-10-17. Atlas no longer checks apps on a timer, and nothing selects these
resources any more (`.scratch/proactivity-wiring/spec.md`); kept for the record of what was built.

Business observations use the ordinary direct Atlas investigation and card communication path.
Current provider context is refreshed before related Open items, after queued waits and card
answers. A changed CRM stage is evidence; it never independently proves payment, deployment or
fulfilment of an unfinished outcome. Observation grants no new external write authority.

HubSpot, Salesforce and Pipedrive use their existing owned-record changed-window readers. Each
object has an independent `business:<object>` position, separate from the Rolodex's acknowledgement.
One bounded provider page is collected per object per pass, with a frozen upper window, retained
pagination and a five-minute overlap for search lag. Initial recent pages establish quiet
fingerprints. Subsequent distinct states are retained atomically before advancing the window.
The selected CRM account and user identity remain those established by sign-in; associated activity
uses current Rolodex CRM links. Current source-ranked evidence accompanies existing links without
silently overwriting a user correction.

Account/grant/global-pause fences apply before each request and retry and after reads. Temporary
provider failures retain cursors, while current-context retries and access questions use the owning
card. Removal prevents further reads/admission. Initial connection assessment remains independent
of the installed check coverage.

`source.list` reports these checks as monitoring only after an actual bounded read. Native CRM
push subscriptions and complete deletion feeds are not installed. Changes older than the bounded
initial window and changes the provider's reader does not expose remain gaps. No live provider,
Linux server or overnight acceptance has been performed by local fixture tests.

Verified provider mechanisms:

- [HubSpot CRM search](https://developers.hubspot.com/docs/api-reference/latest/crm/search-the-crm)
- [Salesforce REST queries](https://developer.salesforce.com/docs/platform/api-rest/guide/using-resources-working-with-searches-and-queries.html)
- [Pipedrive deal APIs](https://developers.pipedrive.com/docs/api/v1/Deals)

Local acceptance: public worker/socket/clock tests in `test_business_observations.py` verify owned
HubSpot/Salesforce/Pipedrive changes, fresh record reads, useful cards, unchanged-state dedup and
exclusion of another user's deal. Final integrated repository and live-source acceptance remain
tracked separately.

Notion and Figma use `business.watch` with `connection_id`, `kind` (`notion.page` or
`figma.file`), exact `resource` and optional `enabled` (default true). Saving first verifies a
real current read through the existing connection. At most 100 exact resources can be selected
per account. Four due resources rotate per pass; no workspace-wide subscription is implied.
Disabling removes the watch and its baseline. Re-enabling gives a new private binding revision,
so an old queued investigation cannot regain authority. Current selection and account grants are
checked before every provider request/retry and after reads, including card-answer continuations.
Watch rows disappear with connection removal.

Notion reads the permitted page's current Markdown with truncation and unknown blocks retained.
Figma reads current design at bounded depth and comments; native authoring remains unavailable.
Exact confirmed Atlas comment receipts are annotated, while unknown writes and independent user
comments remain evidence. Snapshot fingerprints exclude collection times because collection time
is not part of the source snapshot.

GitHub keeps the existing repository picker. Only currently selected repositories are checked,
using current installation availability, recent all-state issue lists and current issue, comment
and optional pull-request detail. Up to 100 recent issue targets are read, four per pass with
independent durable positions; remaining due targets continue on the next bounded pass. Comments
are bounded to the first 100. Repo removal fences each next provider request. Merge or close is
not production deployment proof; observation does not authorize publication or merge.

Stripe, QuickBooks and Xero use existing read-only finance catalogues and current account identity
(Stripe account, QuickBooks realm, Xero tenant). Checks compare at most 100 recent invoices; Stripe
also compares bounded charge, refund and payment-intent records. Exact invoice references on active
Open items receive independent targeted checks beyond the recent-list window, four due references
per pass. Restricted Stripe permissions remain enforced by Stripe; Xero granular scopes are also
checked locally. Current invoice/charge reads and bounded refund/payment-intent recovery are
refreshed again before Atlas runs. Unreadable or missing current evidence never proves payment.
The existing finance permission and uncertain-write rules remain unchanged.

`source.list` states each provider's actual installed bounded coverage, current selection, last
observation and retry problem. Native push delivery is not advertised by these fallback checks.
Removed selections cannot make new selected resources appear monitored using stale positions.
Production versus sandbox identity stays that of the existing provider connection; local fixtures
verify behavior but cannot establish live subscriptions or overnight recovery.

Additional provider references:

- [Notion page Markdown](https://developers.notion.com/reference/retrieve-page-markdown)
- [GitHub repository issues](https://docs.github.com/en/rest/issues/issues#list-repository-issues)
- [Figma file reads](https://developers.figma.com/docs/rest-api/file-endpoints/)
- [Stripe invoice reads](https://docs.stripe.com/api/invoices/list)
- [QuickBooks changed-data capability](https://developer.intuit.com/app/developer/qbo/docs/learn/explore-the-quickbooks-online-api/change-data-capture)
- [Xero invoice reads](https://developer.xero.com/documentation/api/accounting/invoices)

Public fixture acceptance covers all nine connected providers through the engine worker, public
wire and movable clock, including current context, useful cards and no external writes. A queued
Notion investigation disabled and re-enabled under a new watch revision makes no further model
call or card. Full integrated checks and live-provider acceptance remain the final ticket's gates.
