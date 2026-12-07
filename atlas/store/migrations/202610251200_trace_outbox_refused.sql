-- A copy Langfuse refused as malformed (400, 422) is set aside, never dropped: it waits for an
-- Admin's `atlas trace outbox retry` or `discard`.
ALTER TABLE trace_outbox ADD COLUMN refused_at REAL;
