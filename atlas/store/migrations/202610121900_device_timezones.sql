-- The zone each Device's clock was last in, and when that Device's zone last changed: the rep's
-- time zone follows the Device whose own zone changed last.
ALTER TABLE devices ADD COLUMN timezone TEXT;
ALTER TABLE devices ADD COLUMN timezone_since REAL;
