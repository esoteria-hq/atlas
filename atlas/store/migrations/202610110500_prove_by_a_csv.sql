-- What someone is to the rep can rest on a CSV export the rep handed Atlas: the CRM saying so in a
-- relationship column (.scratch/rolodex/issues/16-csv-upload.md). The file's name is kept here, and
-- the row's words ("Lifecycle Stage: Customer") in relationship_quote. A CSV links to no record in
-- a CRM, so it is no crm_links row.

ALTER TABLE people ADD COLUMN relationship_csv TEXT;
