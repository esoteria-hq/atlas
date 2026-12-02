# Pipedrive task procedures

## Find the correct person and deal

Resolve person, organization and deal IDs separately. Search supported fields, then read the
selected deal with its pipeline, stage and owner before changing it; a name match alone is not
an identity match.

## Update pipeline work

Discover the operation and put its path/query fields in parameters and payload in body. Use
existing stage/owner IDs, preserve other fields, and read back the deal. Creating or redefining
pipeline stages is not a record update.

## Capture follow-up activity

Resolve the linked person, organization and deal, then create only the requested
task/note/activity with supported dates and assignees. Reconcile an uncertain result before
logging a second activity; retained campaign activity remains owned by its dispatcher.
