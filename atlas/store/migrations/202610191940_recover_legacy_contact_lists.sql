-- Completed pre-continuation lists may contain only their first bounded rows. Only a spreadsheet
-- read as a contact list is read again: its lines are people from its rows ('who' and their
-- company links) and never what it says, which an AI reading of any other sheet writes.
UPDATE llm_wiki_files SET state = 'listed', last_read = NULL,
    failure_kind = NULL, attempts = 0, retry_at = NULL, why_skipped = NULL
WHERE state = 'read'
  AND extraction_version = '1'
  AND (lower(path) LIKE '%.csv' OR lower(path) LIKE '%.xlsx' OR lower(path) LIKE '%.xls')
  AND EXISTS (SELECT 1 FROM llm_wiki_lines l WHERE l.file_id = llm_wiki_files.id AND l.section = 'who')
  AND NOT EXISTS (SELECT 1 FROM llm_wiki_lines l WHERE l.file_id = llm_wiki_files.id AND l.section = 'said')
  AND NOT EXISTS (SELECT 1 FROM llm_wiki_contacts c WHERE c.file_id = llm_wiki_files.id);
