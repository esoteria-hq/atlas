-- The user's own model server (`store.model_keys`, `model_providers.ServerModel`): the address
-- that served its model list, the tokens it runs the model with (NULL: it didn't say), and
-- whether the model called a tool and takes pictures when the server was checked. NULL for a
-- provider's key, whose address is the provider's.
ALTER TABLE own_model_key ADD COLUMN address TEXT;
ALTER TABLE own_model_key ADD COLUMN window_tokens INTEGER;
ALTER TABLE own_model_key ADD COLUMN acts INTEGER;
ALTER TABLE own_model_key ADD COLUMN sees INTEGER;
