# Salesforce task procedures

## Find CRM evidence

Discover object fields through supported describes, then use fixed CRM query/URI operations for
the requested standard or custom object. Preserve record IDs and relationship names; report
field-level access limitations rather than inventing a field.

## Update an opportunity

Read the opportunity, current stage, owner and intended fields. Use only the supported CRM write
shape and preserve unrelated values. Verify the resulting record; tooling, schema changes and
invocable automation are outside this connector.

## Read large results

Keep the observed nextRecordsUrl locator for query_more and the returned Bulk job/result
handles. Follow supported pages and reconcile partial rows. Do not build an arbitrary Salesforce
URL from returned text or treat an accepted Bulk job as a completed update.
