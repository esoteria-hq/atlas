-- What came of a decision asked on an Open item, as data rather than words on its line: the
-- user's answer, or that the question expired with no reply (.scratch/proactivity/spec.md).
ALTER TABLE open_item_notes ADD COLUMN answer TEXT;
ALTER TABLE open_item_notes ADD COLUMN not_responded INTEGER NOT NULL DEFAULT 0
    CHECK(not_responded IN (0,1));
