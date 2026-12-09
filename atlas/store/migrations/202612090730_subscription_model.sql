-- Optional model override chosen in Settings › Models for the active Claude or ChatGPT
-- subscription (`store.model_keys.choose_subscription`). NULL uses the program's default model.
ALTER TABLE model_subscription ADD COLUMN model TEXT;
