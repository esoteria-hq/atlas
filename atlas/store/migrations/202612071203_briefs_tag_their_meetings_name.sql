-- A brief written before `meeting_title` was kept has its meeting's name only after its kind in
-- its title.
UPDATE briefs
SET meeting_title = substr(title, length('Pre-meeting brief: ') + 1)
WHERE kind = 'pre' AND meeting_title IS NULL
  AND substr(title, 1, length('Pre-meeting brief: ')) = 'Pre-meeting brief: ';
UPDATE briefs
SET meeting_title = substr(title, length('Post-meeting brief: ') + 1)
WHERE kind = 'post' AND meeting_title IS NULL
  AND substr(title, 1, length('Post-meeting brief: ')) = 'Post-meeting brief: ';
