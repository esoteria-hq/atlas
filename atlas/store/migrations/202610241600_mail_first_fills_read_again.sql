-- A Google or Microsoft source's first fill seen done before the Rolodex listed its people from
-- the envelopes was the model's own word, and on both live profiles a sample of the mail
-- (docs/adr/2026-10-24-code-lists-the-people-the-rolodex-reads.md): each is filled again, its
-- people read from the list.
DELETE FROM rolodex_source_fills WHERE source LIKE 'google %' OR source LIKE 'microsoft %';
