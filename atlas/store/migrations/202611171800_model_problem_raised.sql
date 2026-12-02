-- Whether the user's health line says the problem (`model.health`): at once when a run the user
-- started met it, else once a model call failed a minute or more after it was first met
-- (atlas/store/model_holds.py). A problem kept before this was already said, so it stays said.
ALTER TABLE model_problem ADD COLUMN raised INTEGER NOT NULL DEFAULT 0;
UPDATE model_problem SET raised = 1;
