-- The guest the rep named to choose an offered time for everyone (atlas/store/offers.py), read
-- with the replies so their pick books for the group; NULL when every guest must agree, as for
-- every offer made before.
ALTER TABLE offers ADD COLUMN decides_for_group TEXT;
