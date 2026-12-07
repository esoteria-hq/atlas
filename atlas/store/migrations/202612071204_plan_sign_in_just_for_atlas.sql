-- The chosen plan's program signs in from Atlas's own folder for it (`paths.plan_sign_in_dir`),
-- which the program's own sign-in wrote when the user chose a different account for Atlas alone,
-- instead of its own folder, the login the user's terminal uses
-- (`store.model_keys.choose_subscription`). 1 or 0, and never with a pasted token too; the code
-- holds both, not a CHECK, which a release saving a token without knowing this column would break
-- (docs/adr/2026-12-07-atlas-names-the-account-its-plan-runs-on.md).
ALTER TABLE model_subscription ADD COLUMN atlas_sign_in INTEGER NOT NULL DEFAULT 0;
