-- A chat has no name until the model gives it one, and the app shows it as "New chat" until then;
-- it is never named with the start of its first message cut with "…" any more
-- (.scratch/verification-2026-11-03/issues/77-new-chat-until-named.md). A chat that still has such
-- a name loses it, so it reads "New chat" until the engine names it as it starts
-- (`harness.titles.Titler.name_waiting`, since no model runs in a migration). `title_tries`
-- counts the failed tries to name a session, so the engine stops asking at each start.
ALTER TABLE sessions ADD COLUMN title_tries INTEGER NOT NULL DEFAULT 0 CHECK (title_tries >= 0);
UPDATE sessions SET title = NULL, title_source = NULL
WHERE source = 'chat' AND title_source = 'derived' AND title LIKE '%…';
