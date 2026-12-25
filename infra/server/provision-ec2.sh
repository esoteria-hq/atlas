#!/usr/bin/env bash
# Sets up an Atlas server on Ubuntu 24.04 and installs releases.
#
#   provision-ec2.sh install --domain atlas.esoteria.ai dist/atlas-<commit>.tar.gz
#   provision-ec2.sh install --ci dist/atlas-<commit>.tar.gz    # CI: localhost, Caddy's own CA
#   provision-ec2.sh update dist/atlas-<commit>.tar.gz          # scripts/deploy runs this
#   provision-ec2.sh rollback [<commit>]       # back to the release before, or a kept <commit>
#   provision-ec2.sh rollback --restore-databases   # ...and each database as it was before
#
# Every step is fatal: a server whose public door is dead is never reported as set up (old Atlas
# #408). Install is safe to run again: keys, the registry and profiles are never overwritten.
# Update makes the directories install would, copies each profile's database before migrating
# it, then puts the previous release and those copies back when any step or the smoke check
# fails (docs/adr/2026-10-25-a-deploy-copies-each-database-before-migrating.md).
set -euo pipefail

UV_VERSION=0.11.2
CADDY_VERSION=2.11.4
PYTHON_VERSION=3.12
KEEP_RELEASES=3
OPT=/opt/atlas
ETC=/etc/atlas
PROFILES=/srv/atlas/profiles
UNITS=/etc/systemd/system
export DEBIAN_FRONTEND=noninteractive
export UV_PYTHON_INSTALL_DIR=$OPT/python UV_PYTHON_PREFERENCE=only-managed
export UV_CACHE_DIR=/var/cache/atlas/uv UV_NO_PROGRESS=1

die() { echo "provision-ec2: $*" >&2; exit 1; }
step() { echo "==> $*"; }
# GitHub's release downloads sometimes answer 504. Always to a file (-o): a retry after a dropped
# connection starts the file over, where a pipe would already hold the first attempt's part.
download_with_retries() { curl -fsSL --retry 5 --retry-delay 2 --retry-all-errors "$@"; }

[ "$(id -u)" -eq 0 ] || die "run as root"
mode=${1:-}
shift || true
domain=""
release=""
restore_databases=""
copies_for=""
while [ $# -gt 0 ]; do
  case $1 in
    --domain) domain=${2:?--domain needs a name}; shift 2 ;;
    --ci) domain=localhost; shift ;;
    --restore-databases) restore_databases=1; shift ;;
    -*) die "unknown option $1" ;;
    *) release=$1; shift ;;
  esac
done
case $mode in
  install) [ -n "$domain" ] || die "install needs --domain <name> or --ci" ;;
  update | rollback)
    [ -L "$OPT/current" ] || die "no release is installed; run install first"
    domain=$(sed 's|^https://||' "$ETC/server-url")
    ;;
  *) die "usage: provision-ec2.sh install (--domain <name> | --ci) <release.tar.gz>
       provision-ec2.sh update <release.tar.gz>
       provision-ec2.sh rollback [<commit>] [--restore-databases]" ;;
esac
[ -z "$restore_databases" ] || [ "$mode" = rollback ] || die "--restore-databases is rollback's"
[ "$mode" = rollback ] || [ -f "$release" ] || die "release archive not found: $release"

install_packages() {
  step "packages and Caddy $CADDY_VERSION"
  apt-get update -q
  # nodejs runs the Canvas compiler a release carries under canvas/
  # (docs/adr/2026-10-31-canvases-compile-on-the-server.md). ffmpeg cuts a long video into the
  # parts the watchVideo Subagent watches in turn (atlas/tools/video_parts.py).
  apt-get install -y -q curl ca-certificates git util-linux libreoffice-writer libreoffice-calc libreoffice-impress poppler-utils fonts-dejavu fonts-liberation nodejs ffmpeg
  [ "$(caddy version 2>/dev/null | awk '{print $1}')" = "v$CADDY_VERSION" ] && return
  # Caddy's apt repository answers 402 (2026-10); its GitHub .deb is checked against the SHA-512s.
  local deb tmp release_url="https://github.com/caddyserver/caddy/releases/download/v$CADDY_VERSION"
  deb="caddy_${CADDY_VERSION}_linux_$(dpkg --print-architecture).deb"
  tmp=$(mktemp -d)
  download_with_retries -o "$tmp/$deb" "$release_url/$deb"
  download_with_retries -o "$tmp/checksums.txt" "$release_url/caddy_${CADDY_VERSION}_checksums.txt"
  (cd "$tmp" && grep " $deb\$" checksums.txt | sha512sum -c --quiet -) ||
    die "$deb doesn't match Caddy's published checksum"
  apt-get install -y -q "$tmp/$deb"
  rm -rf "$tmp"
}

# The real server only (not --ci): Tailscale for admin logins, the CloudWatch agent for the alarms.
# `tailscale up` is a step for the admin: it prints a login link (README, "A new server").
install_ops_agents() {
  [ "$domain" != localhost ] || return 0
  if ! command -v tailscale >/dev/null; then
    step "Tailscale"
    local script
    script=$(mktemp)
    download_with_retries -o "$script" https://tailscale.com/install.sh
    sh "$script"
    rm -f "$script"
  fi
  if [ ! -x /opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl ]; then
    step "CloudWatch agent"
    local tmp bucket=https://amazoncloudwatch-agent.s3.amazonaws.com/ubuntu
    tmp=$(mktemp -d)
    download_with_retries -o "$tmp/agent.deb" \
      "$bucket/$(dpkg --print-architecture)/latest/amazon-cloudwatch-agent.deb"
    apt-get install -y -q "$tmp/agent.deb"
    rm -rf "$tmp"
  fi
}

# Memory, swap and disk into Esoteria/Atlas, which the alarms watch (old Atlas ADR-1179).
configure_cloudwatch() {
  [ "$domain" != localhost ] || return 0
  step "CloudWatch agent config"
  /opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl -a fetch-config -m ec2 -s \
    -c "file:$OPT/current/infra/server/cloudwatch/amazon-cloudwatch-agent.json"
}

install_uv() {
  if [ "$(uv --version 2>/dev/null | awk '{print $2}')" != "$UV_VERSION" ]; then
    step "uv $UV_VERSION"
    local script
    script=$(mktemp)
    download_with_retries -o "$script" "https://astral.sh/uv/$UV_VERSION/install.sh"
    env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 INSTALLER_NO_MODIFY_PATH=1 sh "$script"
    rm -f "$script"
  fi
}

create_layout() {
  step "accounts and directories"
  id -u atlas-gateway >/dev/null 2>&1 ||
    useradd --system --user-group --no-create-home --home-dir /nonexistent \
      --shell /usr/sbin/nologin atlas-gateway
  install -d -m 0755 -o root -g root "$OPT" "$OPT/releases" /srv/atlas /var/cache/atlas
  install -d -m 0700 -o root -g root /var/backups/atlas /var/backups/atlas/profiles
  # Profiles may pass through to their own home but not list the others.
  install -d -m 0711 -o root -g root "$PROFILES"
  install -d -m 0750 -o root -g atlas-gateway "$ETC"
  [ -e "$ETC/keys.env" ] || install -m 0600 /dev/null "$ETC/keys.env"
  chown root:root "$ETC/keys.env"
  chmod 0600 "$ETC/keys.env"
  [ -e "$ETC/gateway-registry.json" ] || echo '{"profiles": {}}' >"$ETC/gateway-registry.json"
  chown root:atlas-gateway "$ETC/gateway-registry.json"
  chmod 0640 "$ETC/gateway-registry.json"
  echo "https://$domain" >"$ETC/server-url"
  # The gateway's Accounts and Devices; setgid, so the files profilectl (root) makes stay its.
  install -d -m 2770 -o atlas-gateway -g atlas-gateway /var/lib/atlas-gateway
  # Socket directories, recreated at boot: only Caddy (setgid group) reaches the gateway's socket.
  printf 'd /run/atlas 0711 root root -\nd /run/atlas-gateway 2750 atlas-gateway caddy -\n' \
    >/etc/tmpfiles.d/atlas.conf
  systemd-tmpfiles --create /etc/tmpfiles.d/atlas.conf
}

install_python() {
  step "Python $PYTHON_VERSION (shared, read-only)"
  uv python install "$PYTHON_VERSION"
  chmod -R a+rX,go-w "$OPT/python"
}

# Installs a release's packages and saves its bytecode, and Python's own: no profile can write
# there, so each process would compile what's missing again. Checked by the source's hash, never its
# date (every file in a release has its commit's), so changed code is never run from old bytecode.
compile_release() {
  (
    cd "$1"
    umask 022
    PYC_INVALIDATION_MODE=CHECKED_HASH uv sync --frozen --no-dev --extra cloud \
      --python "$PYTHON_VERSION" --compile-bytecode
    .venv/bin/python -m compileall -q -f --invalidation-mode checked-hash atlas \
      "$(.venv/bin/python -c 'import sysconfig; print(sysconfig.get_path("stdlib"))')"
  )
}

# Unpacks and builds a release, then points `current` at it; one already built (.ready) is reused.
install_release() {
  local staging commit dir
  staging=$(mktemp -d "$OPT/releases/.staging.XXXXXX")
  tar -xzf "$1" -C "$staging" --strip-components=1
  commit=$(cat "$staging/RELEASE") || die "release has no RELEASE stamp"
  dir="$OPT/releases/${commit:0:12}"
  step "release ${commit:0:12}"
  if [ -e "$dir/.ready" ]; then
    rm -rf "$staging"
  else
    rm -rf "$dir"
    mv "$staging" "$dir"
    compile_release "$dir"
    chown -R root:root "$dir"
    chmod -R a+rX,go-w "$dir"
    touch "$dir/.ready"
  fi
  point_current "$dir"
}

point_current() {
  ln -sfn "$1" "$OPT/current.next"
  mv -T "$OPT/current.next" "$OPT/current"
}

# Every release that went live, oldest first: the rollback order and what pruning keeps.
record_live() {
  readlink -f "$OPT/current" | xargs basename >>"$OPT/releases/.history"
}

# Keeps the live release and the last that went live (KEEP_RELEASES in all); a failed one goes.
prune_releases() {
  local keep dir
  keep=$({
    readlink -f "$OPT/current" | xargs basename
    [ ! -f "$OPT/releases/.history" ] || tac "$OPT/releases/.history"
  } | awk -v n="$KEEP_RELEASES" '!seen[$0]++ && kept++ < n')
  for dir in "$OPT"/releases/*/; do
    dir=${dir%/}
    grep -qxF "${dir##*/}" <<<"$keep" || rm -rf "$dir"
  done
}

install_units() {
  step "systemd units, memory ceilings, journald caps"
  local src="$OPT/current/infra/server/systemd" total_mib fleet_max
  cp "$src"/*.service "$src"/*.slice "$UNITS/"
  local installed
  installed=$(readlink -f "$OPT/current")
  sed -i "s|$OPT/current|$installed|g" "$UNITS/atlas-gateway.service" "$UNITS/atlas-serve@.service" \
    "$UNITS/atlas-builder.service"
  install -d "$UNITS/atlas-.slice.d" "$UNITS/atlas.slice.d"
  cp "$src/atlas-.slice.d/profile.conf" "$UNITS/atlas-.slice.d/"
  # The fleet ceiling leaves 2 GiB for the OS, Caddy and the gateway, whatever the machine size.
  total_mib=$(($(awk '/^MemTotal:/ {print $2}' /proc/meminfo) / 1024))
  fleet_max=$((total_mib - 2048))
  [ "$fleet_max" -ge 1024 ] || die "at least 3 GiB of memory needed, found ${total_mib} MiB"
  printf '[Slice]\nMemoryHigh=%dM\nMemoryMax=%dM\n' $((fleet_max - 512)) "$fleet_max" \
    >"$UNITS/atlas.slice.d/memory.conf"
  install -d /etc/systemd/journald.conf.d
  # The journal is the log: forwarded to rsyslog it was stored twice, uncapped in /var/log/syslog.
  printf '[Journal]\nSystemMaxUse=2G\nMaxRetentionSec=90day\nForwardToSyslog=no\n' \
    >/etc/systemd/journald.conf.d/atlas.conf
  systemctl daemon-reload
  systemctl restart systemd-journald
}

install_caddy_config() {
  step "Caddy for $domain"
  sed "s/__ATLAS_DOMAIN__/$domain/" "$OPT/current/infra/server/Caddyfile" >/etc/caddy/Caddyfile
  caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
  systemctl enable caddy
  systemctl restart caddy
}

install_admin_commands() {
  printf '#!/bin/sh\nexec %s %s "$@"\n' "$OPT/current/.venv/bin/python" \
    "$OPT/current/infra/server/profilectl.py" >/usr/local/sbin/profilectl
  printf '#!/bin/sh\nexec /usr/bin/python3 %s "$@"\n' \
    "$OPT/current/infra/server/set_key.py" >/usr/local/sbin/set-key
  chmod 0755 /usr/local/sbin/profilectl /usr/local/sbin/set-key
  printf '#!/bin/sh\nexec %s %s "$@"\n' "$OPT/current/.venv/bin/python" \
    "$OPT/current/infra/server/machine_data.py" >/usr/local/sbin/machine-data
  chmod 0755 /usr/local/sbin/machine-data
  # A release from before backups has no timer; rolling back to one keeps the timer it found.
  local timer="$OPT/current/infra/server/systemd/atlas-cloud-backups.timer"
  [ ! -f "$timer" ] || install -m 0644 "$timer" /etc/systemd/system/
  local backup="$OPT/current/infra/server/profile_backup.py"
  if [ -f "$backup" ]; then
    printf '#!/bin/sh\nexec %s %s "$@"\n' "$OPT/current/.venv/bin/python" "$backup" \
      >/usr/local/sbin/profile-backup
    chmod 0755 /usr/local/sbin/profile-backup
    install -m 0644 "$OPT/current/infra/server/systemd/atlas-profile-backups.timer" \
      /etc/systemd/system/
  fi
  systemctl daemon-reload
  if [ -f /etc/atlas/cloud-data.json ]; then systemctl enable --now atlas-cloud-backups.timer; fi
  if [ -f /etc/systemd/system/atlas-profile-backups.timer ]; then
    systemctl enable --now atlas-profile-backups.timer
  fi
}

# Every profile's API and worker, enabled too: a unit a release adds reaches every profile.
restart_services() {
  step "gateway, machine broker, route broker, profiles and the builder"
  systemctl enable atlas-gateway
  systemctl restart atlas-gateway
  systemctl enable atlas-machines
  systemctl restart atlas-machines
  systemctl enable atlas-routes
  systemctl restart atlas-routes
  profilectl restart
  systemctl enable atlas-builder
  systemctl restart atlas-builder
}

smoke_check() {
  step "smoke check"
  local insecure=()
  [ "$domain" != localhost ] || insecure=(-k)
  # Retried quietly: the gateway is restarting, and a new server waits for its certificate.
  curl -fs --max-time 10 --retry 30 --retry-delay 2 --retry-all-errors "${insecure[@]}" \
    --resolve "$domain:443:127.0.0.1" "https://$domain/gateway/health" >/dev/null ||
    die "the gateway doesn't answer through Caddy at https://$domain"
  /usr/bin/python3 "$OPT/current/infra/server/conformance/run.py" --quiet --expected-release "$(cat "$OPT/current/RELEASE")" ||
    die "the conformance checks failed"
  echo "server is up at https://$domain, running $(cat "$OPT/current/RELEASE")"
}

# The steps that make a release live; any failure leaves the server for update to roll back.
# With $copies_for set (the release being deployed), each database is copied before migrating.
go_live() {
  install_units
  configure_cloudwatch
  install_caddy_config
  install_admin_commands
  step "database migrations${copies_for:+, each database copied first}"
  profilectl migrate ${copies_for:+--copy-for "$copies_for"}
  restart_services
  smoke_check
}

# Runs go_live in a subshell with errexit on and leaves its status in $live_status. Never call it
# from a condition (`if`, `||`): bash switches errexit off inside anything run there.
try_go_live() {
  set +e
  (
    set -e
    go_live
  )
  live_status=$?
  set -e
}

update() {
  install_packages
  # Accounts and directories a release added since this server was installed.
  create_layout
  local previous failed live_status started
  previous=$(readlink -f "$OPT/current")
  started=$(date +%s)
  install_release "$release"
  copies_for=$(readlink -f "$OPT/current" | xargs basename)
  try_go_live
  copies_for=""
  if [ "$live_status" -ne 0 ]; then
    failed=$(readlink -f "$OPT/current")
    echo "provision-ec2: the release failed; putting ${previous##*/} back" >&2
    # The databases first, while the failed release's profilectl is live: only copies this
    # deploy took, so a copy from an earlier deploy of the same commit is never put back.
    if ! profilectl restore-databases "${failed##*/}" --taken-since "$started"; then
      # A release whose profilectl can't run never migrated anything either.
      ! find "$PROFILES" -mindepth 3 -maxdepth 3 -name "atlas.db.pre-${failed##*/}" \
        -newermt "@$started" | grep -q . ||
        die "${failed##*/} failed and its database copies couldn't be put back; the server needs a look"
    fi
    point_current "$previous"
    try_go_live
    [ "$live_status" -eq 0 ] || die "${previous##*/} fails too; the server needs a look"
    [ "$failed" = "$previous" ] || rm -rf "$failed"
    die "rolled back to ${previous##*/}"
  fi
  record_live
  prune_releases
}

# Back to `$1` (a kept release's 12-character commit), or the last other release that went live.
# With --restore-databases, each profile's database goes back to the copy taken as $live was
# deployed, which only the release live before it can run; what was written since is lost.
rollback() {
  local live target live_status before
  live=$(readlink -f "$OPT/current" | xargs basename)
  target=${1:-$(tac "$OPT/releases/.history" | awk -v live="$live" '$0 != live {print; exit}')}
  [ -n "$target" ] && [ -e "$OPT/releases/$target/.ready" ] ||
    die "no kept release ${target:-before $live}; kept: $(ls "$OPT/releases" | tr '\n' ' ')"
  if [ -n "$restore_databases" ]; then
    before=$(awk -v live="$live" '$0 == live {found = last} {last = $0} END {print found}' \
      "$OPT/releases/.history")
    [ "$target" = "$before" ] && [ "$before" != "$live" ] ||
      die "the copies taken as $live was deployed hold the databases as ${before:-another release} left them; roll back to ${before:-that release}, or leave out --restore-databases"
    step "putting back each database as it was before $live (what was written since is lost)"
    profilectl restore-databases "$live"
  fi
  step "rolling back from $live to $target"
  point_current "$OPT/releases/$target"
  try_go_live
  [ "$live_status" -eq 0 ] || die "$target fails its checks too; look at the server"
  record_live
}

# Plain statements, never `update && exit`: bash switches errexit off inside a function run there.
case $mode in
  update)
    update
    exit
    ;;
  rollback)
    rollback "$release"
    exit
    ;;
esac
install_packages
install_ops_agents
install_uv
create_layout
install_python
install_release "$release"
copies_for=$(readlink -f "$OPT/current" | xargs basename)
go_live
record_live
prune_releases
step "the health check's read-only login"
bash "$OPT/current/infra/server/health-login.sh"
