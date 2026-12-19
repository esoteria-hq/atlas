-- Partial recency index for semantic past-chat candidate retrieval (`candidate_messages`).
CREATE INDEX IF NOT EXISTS messages_searchable_created_at
    ON messages (created_at DESC, id DESC, session_id, role, compacted)
    WHERE (active = 1 OR compacted = 1)
      AND summary = 0
      AND length(trim(content)) > 0;
