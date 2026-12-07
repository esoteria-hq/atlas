-- The chosen plan's program signs in from Atlas's own folder for it (`paths.plan_sign_in_dir`),
-- which the program's own sign-in wrote when the user chose a different account for Atlas alone,
-- instead of its own folder, the login the user's terminal uses
-- (`store.model_keys.choose_subscription`). Never with a pasted token too.
ALTER TABLE model_subscription ADD COLUMN atlas_sign_in INTEGER NOT NULL DEFAULT 0
    CHECK (atlas_sign_in IN (0, 1) AND (atlas_sign_in = 0 OR token IS NULL));
