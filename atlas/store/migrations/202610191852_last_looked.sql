-- When Atlas last looked at each product of each connection
-- (.scratch/proactive-rounds/issues/07-rounds-dont-redo-work.md): a round that went over it, or a
-- Wake-up that read it for one change, each kind keeping its latest look. A round opens with them.
-- `connection_id` is a connection's id, or `device:<id>` for one of the Mac's apps.
CREATE TABLE last_looked (
    connection_id TEXT NOT NULL,
    product TEXT NOT NULL,
    looked_by TEXT NOT NULL CHECK (looked_by IN ('round', 'wake_up')),
    looked_at REAL NOT NULL,
    PRIMARY KEY (connection_id, product, looked_by)
);
-- The apps a round's first message listed, as [connection_id, product] pairs: the ones its
-- round_note may say it went over.
ALTER TABLE rounds ADD COLUMN apps_json TEXT NOT NULL DEFAULT '[]';
