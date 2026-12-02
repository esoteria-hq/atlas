-- GitHub's news of a coding job a routine's run launched, after that run ended, starts the
-- routine's next run; news set aside because the routine is deleted or paused keeps why
-- (`set_aside`: deleted, paused or off), which the Trail shows. And a coding job on the user's Mac
-- keeps the pull request address whose Repository and number were last looked for
-- (`pr_checked`), so a Mac's pull request is looked for once (atlas/api/mac_coding_jobs.py).
ALTER TABLE github_event_receipts ADD COLUMN set_aside TEXT;
ALTER TABLE coding_jobs ADD COLUMN pr_checked TEXT;
