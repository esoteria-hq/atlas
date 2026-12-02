-- The people the rep set aside from Within reach ("Not interested"): Atlas doesn't suggest them
-- again until the rep brings them back, which deletes the row. Who is within reach is worked out
-- from touches' people on every read (.scratch/rolodex/spec.md, Worked out when read); only the
-- rep's word is stored. Counted in rolodex_changes like every Rolodex table.

CREATE TABLE reach_set_aside (
    person_id TEXT PRIMARY KEY REFERENCES people (id),
    set_aside_at REAL NOT NULL
);

CREATE TRIGGER reach_set_aside_counted_on_insert AFTER INSERT ON reach_set_aside BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER reach_set_aside_counted_on_update AFTER UPDATE ON reach_set_aside BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER reach_set_aside_counted_on_delete AFTER DELETE ON reach_set_aside BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;
