# Prospect lists and campaigns

Prospect lists, company lists, Clay research runs, who is Left out, the Instantly campaigns Atlas made, Stacked campaigns, campaign CRM activity and campaign opt-outs. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

- Prospect lists are `atlas.store.prospects` (`make_list`, `find_list` by id or name,
  `prospect_lists`, `list_rows`, `choose`; `rows_without_email`, the kept rows no app was asked
  for an email yet, and `write_emails`, each row's email and the whole person the app found
  over the row's, never a name still hidden; `rows_to_research`, the kept rows without an answer to a
  question, and `write_research`, each row's `Research`: question, answer, why, source, and
  when it was written (`research_at`); `fills`, how many kept rows hold each column, and
  `sheet_rows`, a page of kept rows with that time, for the list view;
  `drop_left_out`, the kept rows of anyone the user left out since, dropped before any spend or
  send; `rows_without_phone` and `write_phones`, a row's phone and its status, `not_found` for a
  miss, so it isn't asked again): rows numbered from 1, never Rolodex people. Company lists
  (Glossary: Company list) are `atlas.store.company_lists` (`make_company_list`,
  `find_company_list` by id or name, `company_lists`, `company_rows`): companies Atlas's own
  lookups found, each with its LinkedIn page, web address, industry, size, headquarters and
  matching jobs when a hiring search found it, whose people are found next. A research the user approved is
  `atlas.store.research_runs` (`begin_research`, `research_of`, `record_run`,
  `researches_under_way`): its runs in Clay, each run's id kept as soon as Clay gives it, and how
  many rows it dropped first as left out. Who the
  user left out is `atlas.store.left_out`: `left_out_people`, the combined view of each Rolodex
  page's `left_out` (one row per email address on the page) and the campaign-only list of names
  at companies (`leave_out`, the `left_out_people` table); `left_out_among(handles)` the
  addresses, numbers and Slack or WhatsApp handles whose page is Left out, matched as the Rolodex
  compares handles (a number however it is written), with who left them out and why, and `refusal` the words every
  send, invite, offer and card refuses in. Before the Rolodex is started nobody is left out on a
  page, and a check never starts it. Leaving the person at an address out is
  `rolodex_people.leave_out`, which makes their page when they have none.

- The Instantly campaigns Atlas made are `atlas.store.made_campaigns` (`remember_made_campaign`,
  `made_campaign`), by connection id, forgotten when the connection is removed: the only
  campaigns Atlas changes.

Retained Stacked campaigns use campaign_types and store/campaign* for versioned intentions, sourced preparation and exact receipts. See docs/specs/2026-10-13-atlas-stacked-business-workflows.md and docs/adr/2026-10-14-retained-campaign-receipts-own-remaining-outreach.md. Every store mutation commits before awaiting provider work. Stackless so far is Atlas's own lookups on a Sales quote (Atlas balance, `docs/guides/engine/atlas-balance.md`): companies, the people at them, their work emails and US phones, and a campaign Atlas runs from the user's own Gmail or Outlook with the footer, or from Atlas mailboxes bought on a quote (`docs/guides/engine/atlas-balance.md`), renewed or ended at the end of their months.

Campaign CRM activity recording uses selected native HubSpot/Salesforce/Pipedrive accounts, exact observed contact identities and durable per-account receipts. Actual sends/replies and missing people are reconciled independently of outreach; pending CRM updates appear in the existing Task panel. Current requested scope, ownership and Stop fences apply. See `docs/adr/2026-10-14-campaign-activity-keeps-the-selected-crm-current.md`.

Campaign opt-outs are also reconciled when authenticated provider lead status is `-2`,
including queues in the user's own Stacked workspace; the person is left out on their Rolodex
page as asking not to be written to. Failed removal pauses the affected queue
and retains its exclusion and provider roster as pending work; task recovery retries those
removals every five seconds independently of mailbox reads, including after restart.
Partial/malformed/cyclic mailbox inventory reads raise rather than establish absence for ordering
or cancellation. `config.save_line` replaces complete block settings through `config_text`, keeping
unrelated YAML and comments; malformed price-list shapes disable Atlas-supplied lookups.
