-- What kind of model blocker this is (`plan_limit`, `subscription_auth`, `no_model`,
-- `key_refused`, `allowance_used`, `model_error`) and when a usage limit resets (Unix seconds),
-- so Home and the health line can name the cause and auto-clear once the window resets
-- (atlas/store/model_holds.py).
ALTER TABLE model_problem ADD COLUMN kind TEXT;
ALTER TABLE model_problem ADD COLUMN resets_at REAL;
