-- The guess at what someone is that the rep said no to (Atlas's guess, without proof, is shown as
-- a one-tap suggestion while nobody says what they are): it is never offered again, though Atlas
-- reads the same guess later, while a different guess is. NULL while the rep has dismissed none.
ALTER TABLE people ADD COLUMN relationship_guess_dismissed TEXT CHECK (
    relationship_guess_dismissed IN (
        'client', 'prospect', 'partner', 'investor', 'advisor', 'vendor', 'personal', 'not_needed'
    )
);
