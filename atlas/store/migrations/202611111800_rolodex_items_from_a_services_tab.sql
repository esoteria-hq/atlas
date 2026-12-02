-- An email Gmail filed under its Updates, Social or Forums tab: what services send, and a
-- person's mail when a tool of theirs sent it (a CRM's sequence). Its sender is someone to read
-- only once the user wrote to them (`store.rolodex_to_read`); mail kept before reads as 0.
ALTER TABLE rolodex_items ADD COLUMN services_tab INTEGER NOT NULL DEFAULT 0;
