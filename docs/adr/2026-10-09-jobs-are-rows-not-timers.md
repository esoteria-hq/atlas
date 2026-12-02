# Proactive jobs are rows, not systemd timers

Jobs live in each profile's `jobs` table and run inside `atlas worker`. Old Atlas ran them as
per-profile systemd timers and shipped a bug where a timer added later was never enabled on
existing profiles, leaving their Stream empty with nothing reporting it (old Atlas ADR-203).
As rows, a deploy's migration adds a new job to every profile.
