ALTER TABLE connect_cards ADD COLUMN task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL;
ALTER TABLE connect_cards ADD COLUMN instruction_revision TEXT;
ALTER TABLE question_attention ADD COLUMN question_id TEXT;
