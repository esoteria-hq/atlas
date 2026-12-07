-- Cards saved by builds before 0.1.10 in the shape every reader now expects: a launch or add-people
-- card with no `as_proposed` gets an empty one, which matches nothing Instantly shows, so it still
-- stops as changed; an email saved to Drafts before its mailbox was kept names Gmail, as it was
-- shown. Each bumps `state_revision` itself, so `approval_versions` neither counts it as new
-- content nor clears "Atlas has heard this outcome".
UPDATE approvals SET payload = json_set(payload, '$.as_proposed', json('{}')),
    state_revision = state_revision + 1
WHERE kind = 'instantly.send'
  AND json_extract(payload, '$.action') IN ('launch', 'add_people')
  AND json_type(payload, '$.as_proposed') IS NULL;

UPDATE approvals SET outcome = json_set(outcome, '$.mailbox', 'Gmail'),
    state_revision = state_revision + 1
WHERE status = 'dismissed'
  AND json_extract(outcome, '$.saving_to_drafts') = 1
  AND COALESCE(json_extract(outcome, '$.mailbox'), '') = '';
