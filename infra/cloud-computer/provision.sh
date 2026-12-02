#!/usr/bin/env bash
# Sets up a cloud computer on Debian 13: Chrome, the service the user's profile drives, the terminal
# as its own user, the data disk's folders, and the firewall and proxy that keep each to its lane.
#
#   provision.sh install <cloud_computer project dir> [--server <address>]   # the machine image
#   provision.sh set-key-hash <sha256 hex>      # the hash of the key the rep's profile sends
#   provision.sh update <cloud_computer project dir>   # a release from the server, at boot
#   provision.sh data-disk                      # at boot: the data disk at /data, its folders
#
# The server's address (--server) is where the machine takes its key hash and release from as it
# boots (take-release.sh), and the only address the service answers.
#
# Users: cc-browser runs the service and Chrome; cc-terminal runs Atlas's commands; both share
# cc-shared, which owns downloads (Chrome saves, the terminal reads) and work (the terminal makes,
# Chrome uploads). Chrome's profile is cc-browser's alone. The terminal reaches the internet only
# or tinyproxy; UID destination rules block private infrastructure. Chrome reaches the open web
# but not instance metadata or private networks. Every step is fatal; safe to run again.
set -euo pipefail

DATA=/data
OPT=/opt/cloud-computer
ETC=/etc/cloud-computer
HERE="$(cd "$(dirname "$0")" && pwd)"

provision() {
  local source="$1" server="${2:-}"
  packages
  upstream_packages
  chrome
  accounts
  folders
  remember_server "$server"
  keep_provisioning
  desktop
  extensions
  python3 "$HERE/project_storage.py" "${3:-10737418240}"
  service "$source"
  document_runtime
  proxy
  firewall "$server"
  units
}

# A release the server's release endpoint gave the booting machine: its service, and these scripts and units.
update() {
  local source="$1"
  packages
  upstream_packages
  chrome
  folders
  keep_provisioning
  desktop
  extensions
  python3 "$HERE/project_storage.py" "$(cat "$DATA/project-capacity" 2>/dev/null || echo 10737418240)"
  service "$source"
  document_runtime
  proxy
  firewall "$(cat "$ETC/server" 2>/dev/null || true)"
  install -m 0644 "$HERE"/systemd/*.service /etc/systemd/system/
  hibernation_units
  systemctl daemon-reload
}

remember_server() {
  mkdir -p "$ETC"
  if [ -n "$1" ]; then printf '%s\n' "$1" >"$ETC/server"; else rm -f "$ETC/server"; fi
}

# This folder, kept on the machine for its boot-time units (the data disk, taking a release).
keep_provisioning() {
  local kept="$OPT/infra"
  [ "$HERE" = "$kept" ] && return
  install -d -m 0755 "$OPT"
  rm -rf "$kept.next"
  cp -R "$HERE" "$kept.next"
  rm -rf "$kept"
  mv "$kept.next" "$kept"
  chmod -R a+rX "$kept"
}

# The dock uses the installed apps' own icons beside its bundled config and launchers.
desktop() {
  local folder="$OPT/infra/desktop" app icon browser=chromium
  command -v google-chrome-stable >/dev/null && browser=google-chrome
  install -d -m 0755 "$folder/icons"
  convert "$folder/wallpaper-source.png" -resize '1920x1200^' -gravity center -extent 1920x1200 "$folder/wallpaper.png"
  install -m 0644 "$folder/mousepad.gschema.override" /usr/share/glib-2.0/schemas/90-atlas-cloud.gschema.override
  glib-compile-schemas --strict /usr/share/glib-2.0/schemas
  install -d -m 0755 /usr/share/themes/Atlas/openbox-3
  install -m 0644 "$folder/theme/themerc" /usr/share/themes/Atlas/openbox-3/themerc
  python3 "$folder/appearance.py" "$folder"
  convert "/usr/share/icons/hicolor/48x48/apps/$browser.png" "$folder/icons/chrome.png"
  while read -r app icon; do
    rsvg-convert -w 56 -h 56 "$icon" -o "$folder/icons/$app.png"
  done <<'ICONS'
terminal /usr/share/icons/Papirus/48x48/apps/utilities-terminal.svg
files /usr/share/icons/Papirus/48x48/places/folder.svg
editor /usr/share/icons/Papirus/48x48/apps/accessories-text-editor.svg
document /usr/share/icons/Papirus/48x48/apps/libreoffice-writer.svg
spreadsheet /usr/share/icons/Papirus/48x48/apps/libreoffice-calc.svg
ICONS
  chmod -R a+rX "$folder"
  # The service starts Chrome with a flag Chrome warns about in a bar over every page the rep
  # sees on the Screen; this managed policy (Chrome's and Chromium's own) turns the bar off.
  local policies
  for policies in /etc/opt/chrome/policies/managed /etc/chromium/policies/managed; do
    install -d -m 0755 "$policies"
    printf '{"CommandLineFlagSecurityWarningsEnabled": false}\n' >"$policies/atlas.json"
    chmod 0644 "$policies/atlas.json"
  done
}

# The Chrome extensions browser-use runs by default (extensions.py). Chrome writes each one's
# indexed rules into its folder the first time a profile loads it, and every task has a new
# profile, so the folder is Chrome's user's own. A fetch that fails leaves Chrome without it.
extensions() {
  python3 "$HERE/extensions.py" "$OPT/extensions" || true
  chown -R cc-browser:cc-browser "$OPT/extensions" 2>/dev/null || true
}

# The data disk, formatted the first time the machine boots; with none (a test bed), /data stays
# on the system disk. Either way the folders are made with their owners.
data_disk() {
  local device
  device="$(data_device)"
  if [ -n "$device" ]; then
    blkid "$device" >/dev/null 2>&1 || mkfs.ext4 -q -L cc-data "$device"
    install -d -m 0755 "$DATA"
    mountpoint -q "$DATA" || mount "$device" "$DATA"
  fi
  local capacity
  capacity="$(cat "$DATA/project-capacity" 2>/dev/null || echo 10737418240)"
  if [ -f "$DATA/.project-storage/volume.img" ]; then
    # Existing profile links are dangling until their bounded filesystem is mounted.
    python3 "$HERE/project_storage.py" "$capacity"
    capture_data_owners
    folders
  else
    capture_data_owners
    folders
    python3 "$HERE/project_storage.py" "$capacity"
  fi
}

# Capture source numeric owners before normal provisioning maps the top folders to new users.
# The terminal's are read from the home folder, its working folder; a disk from before the home
# folder has only the legacy /data/work.
capture_data_owners() {
  local working="$DATA/home"
  [ -d "$working" ] || working="$DATA/work"
  [ -d "$DATA/browser-profile" ] && [ -d "$working" ] || return 0
  install -d -m 0700 /var/lib/cloud-computer-control
  [ ! -f /var/lib/cloud-computer-control/source-owners.json ] || return 0
  python3 - "$working" <<'OWNERS'
import json
import sys
from pathlib import Path
working = Path(sys.argv[1])
Path('/var/lib/cloud-computer-control/source-owners.json').write_text(json.dumps({
    'browser': Path('/data/browser-profile').stat().st_uid,
    'browser_group': Path('/data/browser-profile').stat().st_gid,
    'terminal': working.stat().st_uid,
    'shared': working.stat().st_gid,
}))
OWNERS
}

# The one whole disk that isn't the system disk's.
data_device() {
  local root
  root="$(findmnt -no SOURCE / 2>/dev/null || true)"
  [[ "$root" == /dev/* ]] || return 0
  root="/dev/$(lsblk -no PKNAME "$root" 2>/dev/null | head -n1)"
  [ "$root" != /dev/ ] || root="$(findmnt -no SOURCE /)"
  lsblk -dnpo NAME,TYPE 2>/dev/null | awk -v root="$root" '$2 == "disk" && $1 != root { print $1; exit }'
}

packages() {
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -q
  apt-get install -y -q -o DPkg::Lock::Timeout=120 --no-install-recommends \
    ca-certificates curl gnupg nftables tinyproxy fonts-liberation fonts-noto-color-emoji adwaita-icon-theme \
    tigervnc-standalone-server xauth openbox tint2 x11-utils bubblewrap xdotool imagemagick xterm mousepad feh xfce4-terminal thunar papirus-icon-theme librsvg2-bin librsvg2-common libglib2.0-bin fonts-dejavu-core \
    python3 python3-venv python3-pip python3-numpy python3-pandas python3-matplotlib python3-pil \
    jq sqlite3 unzip zip poppler-utils tzdata ripgrep \
    git iproute2 libreoffice libreoffice-gtk3 at-spi2-core libatk-adaptor libgail-common gir1.2-gtk-3.0 ffmpeg pcmanfm python3-pyatspi python3-gi dbus-x11 e2fsprogs util-linux
  # Debian packages glab from 13 on; a machine still on the Debian 12 image goes without it until
  # it is rebuilt, rather than failing every boot that takes a release.
  if apt-cache show glab >/dev/null 2>&1; then
    apt-get install -y -q -o DPkg::Lock::Timeout=120 --no-install-recommends glab
  fi
}

# Node 24 LTS from NodeSource and gh from GitHub, each from its maker's signed apt repository, as
# Chrome's is below. Debian 13's own Node is 20, which Node's makers no longer support; NodeSource's
# nodejs carries npm, and replaces Debian's npm on a machine that had it. Both repositories serve
# Debian 12 as well. A boot that takes a release while either maker's site is down keeps the Node 24
# and gh already installed; only a machine without them fails.
upstream_packages() {
  local arch
  arch="$(dpkg --print-architecture)"
  vendor_key /usr/share/keyrings/nodesource.gpg \
    https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key "${NODESOURCE_KEYS[@]}"
  echo "deb [arch=$arch signed-by=/usr/share/keyrings/nodesource.gpg]" \
    "https://deb.nodesource.com/node_24.x nodistro main" >/etc/apt/sources.list.d/nodesource.list
  # NodeSource's build wins over Debian's whatever the version numbers say.
  printf 'Package: nodejs\nPin: origin deb.nodesource.com\nPin-Priority: 600\n' \
    >/etc/apt/preferences.d/nodesource
  vendor_key /usr/share/keyrings/githubcli-archive-keyring.gpg \
    https://cli.github.com/packages/githubcli-archive-keyring.gpg "${GITHUB_CLI_KEYS[@]}"
  echo "deb [arch=$arch signed-by=/usr/share/keyrings/githubcli-archive-keyring.gpg]" \
    "https://cli.github.com/packages stable main" >/etc/apt/sources.list.d/github-cli.list
  chmod 0644 /etc/apt/preferences.d/nodesource
  # apt-get update only warns when a repository doesn't answer, and keeps its older lists.
  apt-get update -q
  if ! apt-get install -y -q -o DPkg::Lock::Timeout=120 --no-install-recommends nodejs gh; then
    upstream_installed || { echo "Node 24 and gh didn't install" >&2; exit 1; }
    echo "couldn't update Node and gh from their makers' repositories; keeping those installed" >&2
  fi
  # A repository that didn't answer would leave Debian's older Node in place without a word.
  upstream_installed || { echo "Node 24 didn't install: $(node --version)" >&2; exit 1; }
}

upstream_installed() {
  node --version 2>/dev/null | grep -q '^v24\.' && command -v gh >/dev/null
}

# The fingerprints of the keys each maker signs its apt repository with. GitHub lists its own in
# cli/cli's docs/install_linux.md; NodeSource publishes none, so its is the one its key URL and
# keyserver.ubuntu.com both gave on 2026-10-30. A maker that changes its key needs a release here.
NODESOURCE_KEYS=(6F71F525282841EEDAF851B42F59B5F99B1BE0B4)
GITHUB_CLI_KEYS=(2C6106201985B60E6C7AC87323F3D4EA75716059 7F38BBB59D064DBCB3D84D725612B36462313325)

# Puts a maker's key in the keyring apt checks its repository with. A keyring that already holds
# just the listed keys is kept without asking the maker; otherwise the key is fetched and taken only
# when each key in it is one listed. A key that can't be fetched, or holds one not listed, keeps the
# keyring already there; with none there, provisioning stops.
vendor_key() {
  local keyring="$1" url="$2" fetched found
  shift 2
  if [ -s "$keyring" ] && [ "$(key_fingerprints "$keyring")" = "$(printf '%s\n' "$@" | sort)" ]; then
    return 0
  fi
  fetched="$(mktemp)"
  if ! curl -fsSL --max-time 60 "$url" -o "$fetched"; then
    keep_key "$keyring" "couldn't fetch $url" "$fetched"
    return 0
  fi
  found="$(key_fingerprints "$fetched")"
  if [ -z "$found" ] || grep -qvxF -f <(printf '%s\n' "$@") <<<"$found"; then
    keep_key "$keyring" "$url holds a key that isn't listed: $(tr '\n' ' ' <<<"$found")" "$fetched"
    return 0
  fi
  if grep -q -- '-----BEGIN PGP PUBLIC KEY BLOCK-----' "$fetched"; then
    gpg --batch --yes --dearmor -o "$keyring.next" "$fetched"
  else
    cp "$fetched" "$keyring.next"
  fi
  rm -f "$fetched"
  chmod 0644 "$keyring.next"
  mv "$keyring.next" "$keyring"
}

keep_key() {
  rm -f "$3"
  [ -s "$1" ] || { echo "$2" >&2; exit 1; }
  echo "$2; keeping $1" >&2
}

# The primary keys' fingerprints in a key file, armored or not, one a line in order.
key_fingerprints() {
  { gpg --batch --show-keys --with-colons "$1" 2>/dev/null || true; } \
    | awk -F: '$1 == "pub" { want = 1; next } $1 == "fpr" && want { print $10; want = 0 }' | sort
}

# Google Chrome on x86-64, the real machine (sites trust it more than Chromium); Debian's Chromium
# where Google ships no Linux build (the ARM test bed).
chrome() {
  if [ "$(uname -m)" = x86_64 ]; then
    curl -fsSL https://dl.google.com/linux/linux_signing_key.pub \
      | gpg --batch --yes --dearmor -o /usr/share/keyrings/google-chrome.gpg
    chmod 0644 /usr/share/keyrings/google-chrome.gpg
    echo "deb [arch=amd64 signed-by=/usr/share/keyrings/google-chrome.gpg]" \
      "https://dl.google.com/linux/chrome/deb/ stable main" >/etc/apt/sources.list.d/google-chrome.list
    apt-get update -q
    apt-get install -y -q -o DPkg::Lock::Timeout=120 google-chrome-stable
  else
    apt-get install -y -q -o DPkg::Lock::Timeout=120 --no-install-recommends chromium
  fi
}

accounts() {
  getent group cc-shared >/dev/null || groupadd --system cc-shared
  for user in cc-browser cc-terminal; do
    id "$user" >/dev/null 2>&1 \
      || useradd --system --create-home --home-dir "/var/lib/$user" --shell /usr/sbin/nologin \
        --groups cc-shared "$user"
  done
}

folders() {
  install -d -m 0755 "$DATA"
  install -d -o cc-browser -g cc-browser -m 0700 "$DATA/browser-profile" "$DATA/browser-use"
  install -d -o cc-browser -g cc-shared -m 2770 "$DATA/downloads"
  install -d -o cc-terminal -g cc-shared -m 2770 "$DATA/work" "$DATA/tasks"
  # The home folder every task shares: the service's file routes and every command write there.
  install -d -o cc-terminal -g cc-shared -m 2770 "$DATA/home"
  install -d -o cc-terminal -g cc-shared -m 2770 "$DATA/commands" \
    "$DATA/projects" "$DATA/repository-transfers"
  # The CLI logins every command sees (gh, glab, npm): the terminal's alone, never the browser's.
  install -d -o cc-terminal -g cc-terminal -m 0700 "$DATA/cli-logins"
  # The saved sign-ins and password managers' state: the service's alone, never a command's
  # (docs/adr/2026-11-15-commands-never-read-the-saved-sign-ins.md). A machine provisioned when
  # commands read them through cc-shared is taken back here.
  local store
  for store in "$DATA/sign-ins" "$DATA/password-managers"; do
    install -d -o cc-browser -g cc-browser -m 0700 "$store"
    find "$store" -mindepth 1 ! -type l -exec chgrp cc-browser {} +
    find "$store" -mindepth 1 -type d -exec chmod 0700 {} +
    find "$store" -mindepth 1 -type f -exec chmod 0600 {} +
  done
  # The service's own records (challenges, LinkedIn's count) live beside the folders above.
  chown cc-browser:cc-browser "$DATA"
  chmod 0751 "$DATA"
  if [ -f "$DATA/capability-limits.json" ]; then
    chown cc-browser:cc-shared "$DATA/capability-limits.json"
    chmod 0640 "$DATA/capability-limits.json"
  fi
}

# The service from its project folder, in its own virtualenv with uv's Python 3.12 (uv's own build,
# not the system's 3.13). Each version keeps its own folder (a virtualenv knows its absolute path),
# and `current` points at the latest.
service() {
  local source="$1" release
  if ! command -v uv >/dev/null; then
    curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh
  fi
  release="$OPT/releases/$(date -u +%Y%m%d%H%M%S)"
  install -d -m 0755 "$OPT/releases"
  cp -R "$source" "$release"
  rm -rf "$release/.venv"
  UV_PYTHON_INSTALL_DIR="$OPT/python" uv sync --frozen --no-dev --project "$release" -q
  # browser_run_code's worker: Playwright from its lockfile, beside the service it runs for
  # (cloud_computer/browser_run_code.py).
  npm ci --omit=dev --no-audit --no-fund --loglevel=error --prefix "$release/run_code"
  # Atlas's coding agent: OpenCode at the version its lockfile pins, each package checked against
  # the lockfile's checksum (cloud_computer/cloud_computer/opencode.py).
  npm ci --omit=dev --no-audit --no-fund --loglevel=error --prefix "$release/coding_agent"
  chmod -R a+rX "$OPT"
  ln -sfn "$release" "$OPT/current"
  # Keep the last three, so a bad one can be rolled back by pointing `current` again.
  ls -1d "$OPT"/releases/* | head -n -3 | xargs -r rm -rf
}

proxy() {
  install -m 0644 "$HERE/tinyproxy.conf" /etc/tinyproxy/tinyproxy.conf
  install -m 0644 "$HERE/package-sources" /etc/tinyproxy/package-sources
  systemctl enable tinyproxy >/dev/null
  systemctl restart tinyproxy
}

firewall() {
  local server="$1"
  install -d -m 0755 /etc/nftables.d
  python3 "$HERE/network_rules.py" "$HERE/cloud-computer.nft" "$server" >/etc/nftables.d/cloud-computer.nft
  # DNS exceptions are restricted to the configured resolver destinations.
  grep -q 'include "/etc/nftables.d/\*.nft"' /etc/nftables.conf \
    || echo 'include "/etc/nftables.d/*.nft"' >>/etc/nftables.conf
  systemctl enable nftables >/dev/null
  systemctl restart nftables
}

units() {
  install -d -m 0750 -g cc-browser "$ETC"
  [ -f "$ETC/key.sha256" ] || install -m 0640 -g cc-browser /dev/null "$ETC/key.sha256"
  install -m 0644 "$HERE"/systemd/*.service /etc/systemd/system/
  hibernation_units
  systemctl daemon-reload
  # The data disk and the release are taken at boot; they run before the service then.
  systemctl enable cloud-computer-data cloud-computer-release >/dev/null
  systemctl enable cloud-computer-screen cloud-computer-desktop cloud-computer-terminal \
    cloud-computer >/dev/null
  systemctl restart cloud-computer-screen cloud-computer-desktop cloud-computer-terminal \
    cloud-computer
}

hibernation_units() {
  install -m 0644 "$HERE"/systemd/*.timer /etc/systemd/system/
  install -d -m 0755 /usr/lib/systemd/system-sleep
  install -m 0755 "$HERE/resume-hook.sh" /usr/lib/systemd/system-sleep/atlas-cloud-computer
  chmod 0755 "$OPT/infra/resume-release.sh"
  chmod 0755 "$OPT/infra/verify-hibernation.sh"
  if [ -f "$OPT/hibernation" ]; then
    systemctl enable cloud-computer-control cloud-computer-resume.timer >/dev/null
  fi
}

set_key_hash() {
  local hash="$1"
  [[ "$hash" =~ ^[0-9a-f]{64}$ ]] || { echo "not a SHA-256 in hex: $hash" >&2; exit 2; }
  install -m 0640 -g cc-browser /dev/null "$ETC/key.sha256"
  printf '%s\n' "$hash" >"$ETC/key.sha256"
  systemctl restart cloud-computer
}


# Prepared read-only libraries for common skill helpers; custom packages stay in task venvs.
document_runtime() {
  python3 -m venv "$OPT/document-runtime"
  "$OPT/document-runtime/bin/pip" install \
    'reportlab>=4.4,<5' 'python-docx>=1.2,<2' 'openpyxl>=3.1,<4' \
    'python-pptx>=1,<2' 'pypdf>=6,<7' 'Pillow>=11,<13'
  chmod -R a+rX "$OPT/document-runtime"
}

case "${1:-}" in
  install)
    [ $# -ge 2 ] || { echo "usage: $0 install <project dir> [--server <address>]" >&2; exit 2; }
    server=""
    [ "${3:-}" = --server ] && server="${4:?--server needs an address}"
    capacity=10737418240
    if [ "${5:-}" = --project-bytes ]; then capacity="${6:?--project-bytes needs a size}"; fi
    if [ "${3:-}" = --project-bytes ]; then capacity="${4:?--project-bytes needs a size}"; fi
    provision "$2" "$server" "$capacity"
    ;;
  set-key-hash) set_key_hash "${2:?usage: $0 set-key-hash <sha256 hex>}" ;;
  update) update "${2:?usage: $0 update <project dir>}" ;;
  data-disk) data_disk ;;
  *)
    echo "usage: $0 install <project dir> [--server <address>] | set-key-hash <hex>" \
      "| update <project dir> | data-disk" >&2
    exit 2
    ;;
esac
