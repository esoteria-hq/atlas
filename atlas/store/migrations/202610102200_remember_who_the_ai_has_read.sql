-- Who the AI has read in the Rolodex (.scratch/rolodex/spec.md, AI reading): one row per person,
-- written with what that read found, so a reading run cut off midway picks up with the next
-- person and nobody is read twice. A short read only told a real ask from a pitch (someone who
-- wrote in lately and got no reply); a full read took facts, a relationship, deals and
-- commitments, and someone short-read is read in full once they qualify; NULL while no read has
-- gone through. `read_to` is the newest touch of theirs a read covered (Unix seconds): what came
-- after it is new to the AI. `failures` counts calls about them that failed (the model refused or
-- cut the answer short), so one person can't hold up everyone behind them; past a few they are
-- read no more.

CREATE TABLE ai_reads (
    person_id TEXT PRIMARY KEY REFERENCES people (id),
    depth TEXT CHECK (depth IN ('short', 'full')),
    read_to REAL,
    failures INTEGER NOT NULL DEFAULT 0,
    read_at REAL NOT NULL
);

CREATE TRIGGER ai_reads_counted_on_insert AFTER INSERT ON ai_reads BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER ai_reads_counted_on_update AFTER UPDATE ON ai_reads BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER ai_reads_counted_on_delete AFTER DELETE ON ai_reads BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;
