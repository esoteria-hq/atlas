ALTER TABLE compaction_attempts ADD COLUMN trigger TEXT NOT NULL DEFAULT 'threshold';
ALTER TABLE compaction_attempts ADD COLUMN coverage_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE compaction_attempts ADD COLUMN duration_ms INTEGER NOT NULL DEFAULT 0;
