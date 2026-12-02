ALTER TABLE sessions ADD COLUMN tool_catalog_hash TEXT REFERENCES frozen_texts(hash);
