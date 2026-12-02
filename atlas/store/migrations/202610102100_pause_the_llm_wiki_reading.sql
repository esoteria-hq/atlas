-- The LLM wiki's reading stops on a Mac at its spending limit until the next day: when it may go
-- on (Unix seconds), NULL while it isn't paused. The LLM wiki's page says "paused until tomorrow".
ALTER TABLE llm_wiki_reading ADD COLUMN paused_until REAL;
