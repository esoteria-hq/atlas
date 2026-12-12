"""The builder (`profilectl work`, root): builds, locks, unlocks and deletes each Account's profile
and cloud computer as its Plan says, emailing the user and telling Esoteria's Slack, which also
hears when Atlas's model can't be called for anyone and when that's over, and when the server's
disk is over 85% used (docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md,
docs/adr/2026-11-04-the-builder-tells-slack-when-the-model-cant-be-called.md)."""
