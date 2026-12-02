# CRM changes

EditCrmRecord: a change to a deal or person in the user's CRM. Moved from `atlas/tools/AGENTS.md`.

- `crm_change.py`: `EditCrmRecord` (chat and proactive runs: a routine's or Atlas's own work, with
  no card, `docs/adr/2026-10-15-atlas-edits-crm-records-without-a-card.md`) executes a change to a
  deal or person in the user's CRM through a scoped internal `crm.change` receipt: `record` is a
  person's Rolodex page (`people/<slug>.md`), an address on it or their name, or a deal's key
  (`companies/<slug>.md#<deal name>`); the record changed is the one the page's CRM link names (a
  person page's `crm`, a deal's own `crm`, in the account it names: `rolodex_people.crm_account`,
  `hubspot:4412`, or the connection's id). `crm` is usually left out; given, it narrows to the
  account it names in any form the model reads one in (`crm_change._called`: the address, the
  connections' or a refusal's line, the connection id, the CRM's or account's name, or the page's
  `hubspot:4412`), and a name that matches no account is refused listing them. An ambiguity lists
  each connection id, accepted as `crm`; a page with no link there is refused: Atlas changes only
  records it read;
  `changes` are a deal's `stage`, `amount`, `close_date` and `next_step`, a person's `title`,
  `phone` and `company`, and `note` adds a note, nothing else (`connections.crm_changes.FIELDS`;
  each CRM keeps fewer: Pipedrive no next step, nor a person's title in a company without contact
  sync (it answers no `job_title` then and refuses one 403: refused naming why), Salesforce no
  contact's company, its Account).
  The record is read live (`crm_changes.record_now`) and refused before execution when a teammate
  owns it there, naming them as the CRM does ("Jordan Lee's record (contact 5513)"); a stage
  must be one of the deal's own pipeline's (case and spacing aside), else refused listing them;
  an amount is a number, a close date year first; a value the record holds already isn't
  changed, and nothing left to change is refused. The payload (`crm_changes.proposal`) holds the
  CRM, the page path or deal key (`subject_id`), the CRM's word and id, the name, each field's value then (`old`) and
  new one under its own name, the note, and a deal's stages. Supported requested reversible
  edits execute through an internal receipt after scope checks. Needs approval on the
  action leaves an editable pending card for `approval.decide`. Execution reads
  the record again (still the user's, the stage still the pipeline's), writes the fields in one
  request, adds the note, reads it back, and the card is done only when every new value is
  held (`crm_changes.same`: a stage case aside, an amount as a number, a phone by its digits); one
  held otherwise fails saying what the CRM holds, a refusal fails with the CRM's words (Pipedrive's
  403 on a person's title too: the field refused, not a lost sign-in; its other 403s say Pipedrive's
  words, and only its "Scope and URL mismatch" asks to connect again), and a
  record that can't be read back ends `unknown` saying so. What was read back keeps the page in
  step (`approvals/crm_changes.py`, the one page write code makes besides Left out): a person
  page's `crm` link (`rolodex_people.link_crm`), or the deal's link, `crm_stage`, stage (forward on
  the ladder or to a close, never back), amount and currency, close and next step on its company
  page (`rolodex_people.update_deal`); a page that can't be written is left to the next reading. Atlas changes
  the CRM on its own only to keep it current: a write-up's Deal update after a call
  (`skills/meeting-write-up`, `docs/adr/2026-11-09-a-write-up-updates-the-deal-in-the-crm.md`) and
  edits its other work finds due, each through the action decision.
