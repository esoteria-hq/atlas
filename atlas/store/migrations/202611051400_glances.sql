-- glances: the text of the Mac's front window, as the user moved to another app, window or page,
-- sent by a Device with Glances switched on (`desktop.glances`), each kept once by the id the Mac
-- made, with the user's day it was taken on (their time zone then). glances_fts indexes its
-- title, address and text for SearchGlances, built as messages_fts is (an external-content FTS5
-- index kept in step by triggers). `seq` is the order Glances were kept in, never reused, for a
-- job's read-to mark. A Glance never changes once kept: it is only added or deleted.
CREATE TABLE glances (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    device_id TEXT NOT NULL,
    taken_at REAL NOT NULL,
    day TEXT NOT NULL,
    app TEXT NOT NULL,
    bundle_id TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT,
    text TEXT NOT NULL,
    kept_at REAL NOT NULL
);

CREATE INDEX glances_by_day ON glances (day, taken_at);

CREATE VIRTUAL TABLE glances_fts USING fts5(
    title,
    url,
    text,
    content = 'glances',
    content_rowid = 'seq'
);

CREATE TRIGGER glances_fts_insert AFTER INSERT ON glances BEGIN
    INSERT INTO glances_fts (rowid, title, url, text)
    VALUES (new.seq, new.title, new.url, new.text);
END;

CREATE TRIGGER glances_fts_delete AFTER DELETE ON glances BEGIN
    INSERT INTO glances_fts (glances_fts, rowid, title, url, text)
    VALUES ('delete', old.seq, old.title, old.url, old.text);
END;
