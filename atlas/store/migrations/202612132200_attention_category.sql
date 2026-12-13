ALTER TABLE attention_offers ADD COLUMN category TEXT NOT NULL DEFAULT '';
CREATE INDEX idx_attention_offers_category_outcome ON attention_offers(category, outcome, offered_at);
