---
name: using-coresignal
description: "When the user wants Coresignal work beyond one quick lookup: searching companies, people or job postings, enriching a list, headcount or posts over time, or paging through every result, all of which spend the user's Coresignal credits, read this before your first Coresignal step."
---

# Using Coresignal

For CRM or campaign work spanning several vendor operations, load `using-sales-apis`, then
use `SearchAppActions` with `app: coresignal` and inspect each returned schema before calling it.
The connected server/catalogue and current effect rules determine availability; this guide
does not grant missing features or override a denied operation.

## Supported workflow context

companies, people and job postings, their posts and headcount over time, and your credits

Lookups of companies, people, jobs and posts, which can spend your vendor credits within the requested scope

## Discovery and execution

1. Honor the provider/account the user requested. For this app, use SearchAppActions with app and the requested task words; when an account is named, include connection. Its results come from the current MCP tool list or Atlas's shipped REST catalogue. Inspect the exact input schema, required fields and effects before RunAppAction.
2. If several accounts are eligible and the request does not resolve them, ask which. Keep the selected connection on subsequent calls and recovery. A revoked/denied connection remains unavailable; do not bypass it via another account or browser.
3. Use only currently supported actions. This guide explains usage, not every capability the vendor advertises. The app may satisfy several workflow requirements; check each output independently. Preserve identity, provider evidence, status and timestamps. An address is not verification and an asynchronous job is not a completed result.
4. Calls use the user's credentials through Atlas's connector. Never ask for secrets in chat, copy keys into files/terminal commands or install an upstream vendor CLI. Sign-in takes the user through the existing protected handoff flow.
5. Requested research can use the user's vendor credits within the scope checked by the runtime. Sending, enrollment that can send and campaign launches retain their exact action review. Stacked execution follows those same rules. Draft/research-only requests cannot authorize sending. Unsupported or denied effects remain refused.
6. Validate actual outcomes and report partial or uncertain work. Reconcile a timeout before repeating a charge/write/send. CRM logging failure never authorizes another send. These calls spend the user's own credits, never their Atlas balance. Atlas's own service can do a step this app can't only where it is offered for this user, on a Quote card, never as a silent replacement.

## Multiple operations and composite workflows

Choose the operation for the required result, not a fixed provider order. Inspect inputs, prerequisites, batching, asynchronous polling and all declared effects. One configured workflow can yield contact data, verification, research and qualification, but accept each only with its evidence. Reuse acceptable fresh results and perform only missing requirements. A broad workflow that also sends or changes records requires those effects within the user's actual request.

Tone, targeting and exclusions belong to the current workflow/plan; provider usage remains account-independent. Save lasting workflow changes only when requested and preserve complete personal replacement semantics.

## Credit-bearing operations

These configured operation names can consume the user's vendor credits; discover their live schemas and current availability. They are not Atlas prices.

- read_base_company
- find_base_company
- read_clean_company
- find_clean_company
- enrich_clean_company
- read_multi_source_company
- find_multi_source_company
- enrich_multi_source_company
- read_base_employee
- find_base_employee
- read_clean_employee
- find_clean_employee
- enrich_clean_employee
- read_multi_source_employee
- find_multi_source_employee
- enrich_multi_source_employee
- read_company_headcounts
- find_company_headcounts
- read_base_job
- read_multi_source_job
- read_post_company
- read_post_employee
- preview_base_companies
- preview_base_company_query
- preview_base_employees
- preview_base_employee_query
- preview_base_jobs
- preview_base_job_query
- preview_clean_company_query
- preview_clean_employee_query
- preview_multi_source_companies_by_filter
- preview_multi_source_company_query
- preview_multi_source_employee_query
- preview_multi_source_job_query
- agentic_search_fast
- agentic_search_reasoning

## Sales access boundary

Use discovered sales operations for prospecting, CRM records and relationships, lists/tags,
notes and follow-up tasks, campaign preparation and requested execution, replies, suppression
and analytics. Read user/team directories to choose an existing owner, and read field/pipeline
metadata to use existing definitions. Balance/usage reads never authorize a purchase.

Atlas excludes purchasing, billing changes, credentials, workspace access/security changes, DNS
changes, schema/pipeline-definition changes, permanent deletion/merge and broad automation
activation. Removing a list/campaign membership or relationship is distinct from deleting its
underlying record. A review decision cannot override these exclusions. Disabled vendors stay
unavailable. Load `using-sales-apis` for current discovery, scope and outcome rules.

Load using-connected-apps for shared account and outcome rules, and read references/workflows.md for the provider task procedure.
