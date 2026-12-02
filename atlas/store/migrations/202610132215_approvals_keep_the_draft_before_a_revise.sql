-- A waiting card the rep changed in words (approval.revise) keeps the version just before, so
-- Undo (approval.revise_undo) puts it back; NULL when there is nothing to undo.
ALTER TABLE approvals ADD COLUMN revised_from TEXT;
