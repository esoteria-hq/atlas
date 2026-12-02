-- The folders at the home folder's top the cloud computer moved old Projects to, as it named them
-- in its answer to the move list (a JSON list): a `~/` path into one is the cloud computer's, not
-- the user's Mac's (`home_paths.in_home_folder`).
ALTER TABLE home_move_ins ADD COLUMN project_folders TEXT NOT NULL DEFAULT '[]';
