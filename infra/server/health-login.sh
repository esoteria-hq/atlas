#!/usr/bin/env bash
# The health check's login, `atlas-health`: it reads and never changes anything (scripts/health/).
#
#   sudo health-login.sh                     # the account and its allow-list; safe to run again
#   sudo health-login.sh '<ssh public key>'  # ...and lets that key sign in
#
# It has no password and no admin rights. It reads every unit's logs (the systemd-journal group)
# and what any account sees (memory, disk, processes, units). As root it may run only the reads
# in its sudoers file below; each profile's folder stays closed to it. Removing it:
# `userdel -r atlas-health && rm /etc/sudoers.d/atlas-health`.
set -euo pipefail

ATLAS=/opt/atlas/current/.venv/bin/atlas
RULES=/etc/sudoers.d/atlas-health

id -u atlas-health >/dev/null 2>&1 ||
  useradd --create-home --shell /bin/bash --groups systemd-journal atlas-health
usermod --append --groups systemd-journal atlas-health
passwd --lock atlas-health >/dev/null

draft=$(mktemp)
trap 'rm -f "$draft"' EXIT
cat >"$draft" <<EOF
# The health check's reads as root (infra/server/health-login.sh). Nothing here writes.
atlas-health ALL=(root) NOPASSWD: /usr/local/sbin/profilectl list
atlas-health ALL=(root) NOPASSWD: /usr/bin/du -sm /srv/atlas/profiles/*
atlas-health ALL=(root) NOPASSWD: $ATLAS trace list *
atlas-health ALL=(root) NOPASSWD: $ATLAS model-balance, $ATLAS model-balance *
EOF
visudo --check --file="$draft" >/dev/null
install -m 0440 -o root -g root "$draft" "$RULES"

if [ $# -gt 0 ]; then
  home=$(getent passwd atlas-health | cut -d: -f6)
  install -d -m 0700 -o atlas-health -g atlas-health "$home/.ssh"
  keys="$home/.ssh/authorized_keys"
  touch "$keys"
  grep -qxF "$1" "$keys" || echo "$1" >>"$keys"
  chown atlas-health:atlas-health "$keys"
  chmod 0600 "$keys"
fi
echo "atlas-health: reads logs, and as root only: $(grep -c NOPASSWD "$RULES") allowed reads"
