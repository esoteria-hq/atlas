-- A row's phone keeps where it came from, or that the lookup found none ('not_found'), so a
-- phone lookup never asks about the row again (atlas/store/prospects.py).
ALTER TABLE prospect_rows ADD COLUMN phone_status TEXT NOT NULL DEFAULT '';
