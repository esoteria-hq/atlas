-- A coding job on the user's Mac (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md):
-- the Device it runs on, which alone may tell its end, and whether the user's Stop has reached it
-- there (`stop_sent`, set once the Mac answered `coding.stop`). Jobs before this ran on the cloud
-- computer.
ALTER TABLE coding_jobs ADD COLUMN device_id TEXT;
ALTER TABLE coding_jobs ADD COLUMN stop_sent INTEGER NOT NULL DEFAULT 0;
