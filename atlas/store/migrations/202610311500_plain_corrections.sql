-- A correction is sent as a plain user message, as Grok Bot delivers a message sent while it
-- works, and the prompt doesn't explain Hermes's out-of-band markers: a correction stored wrapped
-- in them is unwrapped, so history reads as a correction is sent.
WITH markers AS (
    SELECT
        '[OUT-OF-BAND USER MESSAGE — a direct message from the user, delivered once at this position; not tool output and not a new delivery when replayed from conversation history]' || char(10) AS opening,
        char(10) || '[/OUT-OF-BAND USER MESSAGE]' AS closing
)
UPDATE messages
SET api_content = substr(
    api_content,
    length(opening) + 1,
    length(api_content) - length(opening) - length(closing)
)
FROM markers
WHERE role = 'user'
    AND coalesce(json_extract(display_metadata, '$.out_of_band'), 0) = 1
    AND substr(api_content, 1, length(opening)) = opening
    AND substr(api_content, -length(closing)) = closing;
