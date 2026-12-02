-- The model that wrote an assistant message's encrypted reasoning items: OpenAI accepts them back
-- only from that model, so after a switch in config/models.yaml the transport leaves them out.
ALTER TABLE messages ADD COLUMN reasoning_model TEXT;

-- Reasoning stored before this was written by the session's model.
UPDATE messages SET reasoning_model = (SELECT model FROM sessions WHERE sessions.id = messages.session_id)
WHERE reasoning_items IS NOT NULL;
