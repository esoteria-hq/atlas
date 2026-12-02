-- A routine's runs no longer tell the chat it was asked in what they found
-- (docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md); the chat stays on the
-- routine for its runs to open. Keep routine_findings for the preceding release's readers
-- during deployment or rollback (CODING_STANDARDS.md: expand, then contract).
-- Notices of what one told settle.
UPDATE task_notifications SET delivered = 1 WHERE kind = 'news';
