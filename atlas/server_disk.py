"""The share of the server's disk in use past which it counts as full, a leaf that imports nothing:
the CloudWatch disk alarm's mark (`atlas-server-2-disk-high`, infra/server/README.md), past which
Esoteria's Slack hears of it each day it stays over (`builder.Builder._mark_disk`) and the daily
backups and a deploy's database copies are refused, so that they never leave less than the rest
free (infra/server/backups.py, `SPARE_DISK`)."""

DISK_FULL = 0.85
