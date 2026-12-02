-- The gateway Device each computer on the device line signed in as (its own key), so a sign-in
-- in Settings can be matched to the computer; null for one on the shared key, or never through
-- the gateway (development).
ALTER TABLE devices ADD COLUMN signed_in_as TEXT;
