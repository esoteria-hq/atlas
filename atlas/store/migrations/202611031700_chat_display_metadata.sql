-- New chat display fields stay apart from the closed metadata shape older engines read.
ALTER TABLE messages ADD COLUMN chat_display_metadata TEXT;
UPDATE messages
SET chat_display_metadata = json_object(
        'private', coalesce(json_extract(display_metadata, '$.private'), 0),
        'sent', coalesce(json_extract(display_metadata, '$.sent'), 0),
        'reaction', json_extract(display_metadata, '$.reaction')
    ),
    display_metadata = json_remove(display_metadata, '$.private', '$.sent', '$.reaction')
WHERE json_type(display_metadata, '$.private') IS NOT NULL
   OR json_type(display_metadata, '$.sent') IS NOT NULL
   OR json_type(display_metadata, '$.reaction') IS NOT NULL;
