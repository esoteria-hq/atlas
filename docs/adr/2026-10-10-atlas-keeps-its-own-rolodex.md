# Atlas keeps its own Rolodex rather than running an open-source CRM

Atlas keeps the rep's people, companies, deals and touches in its own tables in each profile's
database, written in Python, so chat and Compose can answer "when did we last talk, who owes
what" without calling anything, and so a rep with no CRM at work still has a record. Whatever
CRM the rep's company uses (HubSpot, Salesforce, Pipedrive and others) is read into the Rolodex.
We borrow ideas, chiefly from trycompai/crm (MIT), but run no open-source CRM inside Atlas.

Atlas does not keep the rep's CRM up to date in the background. CRMs already log email and
meetings from connected inboxes and calendars, and in 2026 HubSpot (Smart Deal Progression) and
Salesforce (Agentforce) ship their own AI that updates deal stage, amount, close date and next
steps. A second writer would duplicate that work and fight it. Atlas changes the CRM only when
the rep asks, through an approval card.

## Considered Options

- **Run an open-source CRM per rep or shared** (trycompai/crm, Twenty, Atomic, Frappe, EspoCRM,
  Krayin, Odoo and others, surveyed 2026-10-10 in `.scratch/rolodex/research/open-source-crms.md`).
  Each needs its own database server and workers, so one per rep is heavy. One shared copy mixes
  every rep's data and gives a second way to change records that skips the rep's approval. Most
  of the good ones are AGPL. trycompai/crm is MIT, but it is a single-team app with its own
  sign-in, mail sync, agent and approvals, no HubSpot sync, and no merges since 2026-08-21.
- **Store nothing and read HubSpot live.** HubSpot search allows 5 requests a second, lags behind
  changes and knows no Gmail, Outlook or Calendar touch nobody logged; reps without a CRM get
  nothing.
- **Port old Atlas's contact spine as it was** (`.scratch/rolodex/research/old-atlas-crm.md`). Its
  rules were hard-won, but it keyed a person by one email address, kept AI opinions and copies of
  the timeline as columns, had no unique key on touches and no CRM ids, and grew to about 50k
  lines. We keep its rules, not its shape.

The store design is superseded by `2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md`: the Rolodex is a folder of pages the model writes. Running no open-source CRM, and changing the user's CRM only on request, stand. Since 2026-11-09 a meeting's write-up also updates the deal the call was about unless the user switched that off (`2026-11-09-a-write-up-updates-the-deal-in-the-crm.md`).
