-- Count every dispatched attempt against its project's allocated console quota.
CREATE TABLE youtube_quota_requests (
    id TEXT PRIMARY KEY,
    project TEXT NOT NULL,
    task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    quota_day TEXT NOT NULL,
    bucket TEXT NOT NULL CHECK(bucket IN ('search','other')),
    units INTEGER NOT NULL CHECK(units > 0)
);
