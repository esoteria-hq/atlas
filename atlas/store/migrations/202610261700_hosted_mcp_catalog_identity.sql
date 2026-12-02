-- Bind hosted catalog identity to independent account slots without changing existing sources.
ALTER TABLE custom_mcp ADD COLUMN preset_id TEXT;
