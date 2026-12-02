-- Hermes's loop guardrails count each call by what it asked (`operation`, and the hash of its
-- canonical arguments in `fingerprint`) and what came back, per Task and the direction it was
-- given (`revision`), so the counts carry across quanta and restarts and start afresh with a new
-- direction. The earlier fingerprints mixed the direction into one hash and count nothing now.
DELETE FROM task_progress;
ALTER TABLE task_progress ADD COLUMN revision TEXT NOT NULL DEFAULT '';
-- sha256 of the canonical result ('' when refused).
ALTER TABLE task_progress ADD COLUMN result TEXT NOT NULL DEFAULT '';
ALTER TABLE task_progress ADD COLUMN failed INTEGER NOT NULL DEFAULT 0;
-- The call changes something, so working it is progress for the failures before it.
ALTER TABLE task_progress ADD COLUMN changes INTEGER NOT NULL DEFAULT 0;
-- What a refusal set aside: 'call' (these arguments) or 'tool'; NULL for a call that ran.
ALTER TABLE task_progress ADD COLUMN refused TEXT CHECK (refused IN ('call','tool'));
CREATE INDEX task_progress_by_direction ON task_progress(task_id,revision,id);
