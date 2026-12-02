-- Why the model can't be called in the server's words (the API and its key or account), beside the
-- user's plain words in `problem`: Esoteria's Slack hears it through the builder, the user never
-- does (atlas/store/model_holds.py). NULL on a problem an older release kept.
ALTER TABLE model_problem ADD COLUMN cause TEXT;
