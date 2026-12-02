-- Compression's summary of a session's compacted messages
-- (docs/adr/2026-10-09-compression-rewrites-a-session-in-place.md): a `user` row sent to the
-- model ahead of every other active message, never shown to the rep, found by search or
-- edited. A later compression compacts it with the rest.
ALTER TABLE messages ADD COLUMN summary INTEGER NOT NULL DEFAULT 0;
