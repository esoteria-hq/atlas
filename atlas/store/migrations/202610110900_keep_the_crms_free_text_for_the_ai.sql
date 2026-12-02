-- The free text a CRM holds on a record (.scratch/rolodex/spec.md, CRM connections: a note's
-- words, the notes of a call or a meeting), kept on the record's CRM link for the AI reading,
-- which reads it beside the mail. Never a logged email's body: no email body is stored. `read_at`
-- is when Atlas first read the text as it is now (Unix seconds, Atlas's clock): the same words
-- read again keep it, changed words move it, so the AI reads again only what is new to it. A
-- record whose text the CRM emptied keeps its row with no words (the Rolodex deletes nothing).
--
-- `ai_reads.crm_read_to` is the newest `read_at` of the CRM text a person's read covered: a
-- person with CRM text read after it is read again, over only that text.

CREATE TABLE crm_texts (
    crm_link_id INTEGER PRIMARY KEY REFERENCES crm_links (id),
    text TEXT NOT NULL,
    read_at REAL NOT NULL
);

CREATE TRIGGER crm_texts_counted_on_insert AFTER INSERT ON crm_texts BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER crm_texts_counted_on_update AFTER UPDATE ON crm_texts BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER crm_texts_counted_on_delete AFTER DELETE ON crm_texts BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

ALTER TABLE ai_reads ADD COLUMN crm_read_to REAL;
