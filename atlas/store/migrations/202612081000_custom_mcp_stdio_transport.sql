ALTER TABLE custom_mcp ADD COLUMN transport TEXT NOT NULL DEFAULT 'http' CHECK (transport IN ('http', 'stdio'));
ALTER TABLE custom_mcp ADD COLUMN command TEXT NOT NULL DEFAULT '';
ALTER TABLE custom_mcp ADD COLUMN args TEXT NOT NULL DEFAULT '[]';
ALTER TABLE custom_mcp ADD COLUMN env_keys TEXT NOT NULL DEFAULT '[]';
