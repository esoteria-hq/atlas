# Sales workflows

- New lead: search by email, read matching records, inspect Leads field metadata, create one
  record with required fields, inspect its status/ID, then read it back.
- Pipeline update: locate the deal and current stage; inspect allowed Stage values, update the
  selected ID and verify stage/amount/date. Do not invent stage names or missing values.
- Follow-up: inspect Tasks metadata and related contact/deal IDs; create the requested task with
  a clear due date and owner. A task is not a sent email.
- Notes: identify Parent_Id and its module from metadata; preserve the requested text and
  verify the new note. Notes search is not offered; list/read supported notes instead.
- Recovery: token refresh is managed by Atlas. Reconnect for revoked grants. For rate limits,
  respect the provider's wait. After a timeout on a write, search/read for the intended result
  before retrying. Inspect each partial failure separately.

Original Atlas guide: the recovered Zoho CRM catalog declared no source skill files.
