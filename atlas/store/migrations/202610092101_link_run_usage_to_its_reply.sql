-- A run call's usage names the assistant message its reply was stored as, so compression can tell
-- whether that reply is still in the conversation (an edit takes it out). Side calls store no
-- reply and leave it null; so do run calls recorded before this.
ALTER TABLE usage ADD COLUMN message_id INTEGER;
