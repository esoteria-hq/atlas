-- Unreadable promise sources retry a bounded number of times before resting as unavailable.
ALTER TABLE promise_source_retries ADD COLUMN attempts INTEGER NOT NULL DEFAULT 1;
