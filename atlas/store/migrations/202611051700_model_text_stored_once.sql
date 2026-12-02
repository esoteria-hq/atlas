-- A message's model text (`api_content`) is stored only when it differs from its content
-- (`store.sessions`); NULL already meant the model is sent the content, so a copy equal to it is
-- dropped. One UPDATE of that column alone (no search index reads it), no table rebuild. It frees
-- the copies' pages inside the database file only; this branch's one-time `profilectl compact`
-- gives them back to the disk.
UPDATE messages SET api_content = NULL WHERE api_content = content;
