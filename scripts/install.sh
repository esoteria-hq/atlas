#!/bin/bash
# Installs, updates or removes a Self-hosted Atlas on this Mac or Linux computer in one command
# (docs/adr/2026-11-29-a-self-hosted-atlas-installs-with-one-command.md):
#
#   curl -fsSL https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.sh | bash
#   curl -fsSL …/install.sh | bash -s -- --from ~/code/atlas --cloud-computer docker
#
# It never asks anything, so a program (the Mac app's first launch) can run it as a person does.
# On Linux with no systemd user session (a container, WSL without systemd) it starts the engine
# and Atlas's Chrome itself, and `atlas-service start` in its folder starts them after a restart.
# Running it again updates the code and its packages and restarts the engine; the profile's data
# and keys are never replaced. Written for macOS's /bin/bash 3.2 and both BSD and GNU tools.
#
# Exit codes: 0 done; 1 a step failed (its lines are in install.log); 2 a flag it doesn't know;
# 3 a program it needs is missing; 4 this computer isn't one it supports; 5 another install is
# running; 6 the code couldn't be fetched; 7 its packages couldn't be installed; 8 the engine
# didn't start or answer; 9 installed and running, but the cloud computer asked for didn't start;
# 10 installed and running, but Atlas's Chrome didn't start.
#
# With --machine, every line on stdout is tab-separated, its first field its kind:
#   step <id> <words> | note <words> | next <words> | done <engine address> |
#   failed <code> <words> [<a command that fixes it, for the user to run>]

UV_VERSION=0.11.2
DEFAULT_SOURCE=https://github.com/esoteria-hq/atlas
DEFAULT_PORT=8700
MAC_LABEL=ai.esoteria.atlas.engine
KEYCHAIN_SERVICE=ai.esoteria.atlas
# Prints yes when the profile's database (its path the one argument) holds anything sealed with
# the Vault's key, no when it doesn't or doesn't exist yet. install.ps1 runs the same line.
VAULT_SEALED_CHECK='import sqlite3, sys; from pathlib import Path; from atlas.store import vault; db = Path(sys.argv[1]); print("yes" if db.exists() and vault.holds_sealed(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) else "no")'
MAC_EXIT_TIMEOUT=120
LINUX_UNIT=atlas.service
MAC_APP_URL=https://downloads.esoteria.ai/atlas/stable/darwin/universal/Atlas-latest.dmg
# Each Linux chip's feed folder, beside its newest AppImage (scripts/publish_desktop.py).
LINUX_APP_FEEDS=https://downloads.esoteria.ai/atlas/stable/linux
LINUX_APP_PLACE="$HOME/Applications/Atlas.AppImage"
# The keys a Linux feed must be signed by: desktop/build/linux-update-keys.pem as it is, copied here
# because this script runs on its own (tests/scripts/test_install_linux_app.py holds them equal).
LINUX_UPDATE_KEYS='# The Ed25519 public keys a Linux update feed must be signed by, one PEM block each
# (docs/adr/2026-12-04-linux-updates-are-signed-by-esoterias-release-key.md). The app is built
# with them, scripts/publish_desktop.py checks each signature against them before it publishes,
# and scripts/install.sh carries a copy of this whole file.
#
# The release key of Esoteria, added 2026-12-05. Its private half is the secret
# LINUX_UPDATE_SIGNING_KEY of the desktop-release environment.
-----BEGIN PUBLIC KEY-----
MCowBQYDK2VwAyEAJPmnaqVYYlpKQU1TtYBcw6w2O1+NXmDIUCjM5uVnI+I=
-----END PUBLIC KEY-----
'
CHROME_LABEL=ai.esoteria.atlas.chrome
CHROME_UNIT="atlas-chrome.service"
CHROME_PORT=8791
CHROME_VERSION=158.0.8127.88
# The Codex the app installs for the ChatGPT plan, into ~/.local/bin as Codex's own installer does
# (codex_program.KNOWN_GOOD, desktop/src/main/self-hosting/plan-installs.ts).
CODEX_VERSION=0.172.0
ESOTERIA_APPS="GOOGLE_DESKTOP_CLIENT_ID GOOGLE_DESKTOP_CLIENT_SECRET MS_DESKTOP_CLIENT_ID SLACK_DESKTOP_CLIENT_ID LINEAR_DESKTOP_CLIENT_ID ATLAS_GITHUB_DESKTOP_CLIENT_ID"

set -u
set -o pipefail

usage() {
  cat <<'EOF'
Installs Atlas's engine on this computer and keeps it running.

  install.sh [--from <git address or folder>] [--ref <branch, tag or commit>] [--port <n>]
             [--cloud-computer docker] [--no-browser | --browser] [--listen <address> | --no-listen]
             [--no-app] [--machine]
  install.sh --uninstall [--remove-data] [--machine]

  --from            where to get Atlas's code (default: https://github.com/esoteria-hq/atlas)
  --ref             which version of it (default: that source's own)
  --port            the engine's port on 127.0.0.1 (default: 8700)
  --cloud-computer  docker: also run Atlas's cloud computer in Docker on this computer
  --no-browser      don't give Atlas its own Chrome on this computer (remembered; --browser undoes it)
  --listen          let the Atlas app on your other computers reach this engine at <address>, this
                    computer's address on your network or Tailscale (such as 192.168.1.20), and
                    print the connect code they take (remembered; --no-listen undoes it)
  --no-app          on a Mac, don't download the Atlas app
  --machine         tab-separated progress lines, for a program to read
  --uninstall       remove the engine's service and code; your data stays
  --remove-data     with --uninstall, delete your Atlas data too

ATLAS_HOME names the data's folder (default: ~/.atlas), ATLAS_INSTALL_DIR the code's
(default: ~/.local/share/atlas), ATLAS_INSTALL_UV a uv to use instead of downloading one.
GOOGLE_DESKTOP_CLIENT_ID, GOOGLE_DESKTOP_CLIENT_SECRET, MS_DESKTOP_CLIENT_ID,
SLACK_DESKTOP_CLIENT_ID, LINEAR_DESKTOP_CLIENT_ID and ATLAS_GITHUB_DESKTOP_CLIENT_ID, when set, go
into the data's keys.env for the engine, each replacing its earlier line; the signed Mac app
passes Esoteria's own.
EOF
}

machine=""
log=/dev/null

say_step() {
  if [ -n "$machine" ]; then printf 'step\t%s\t%s\n' "$1" "$2"; else printf '==> %s\n' "$2"; fi
  printf '\n== %s\n' "$2" >>"$log"
}
say_note() {
  if [ -n "$machine" ]; then printf 'note\t%s\n' "$1"; else printf '    %s\n' "$1"; fi
}
say_next() {
  if [ -n "$machine" ]; then printf 'next\t%s\n' "$1"; else printf '  - %s\n' "$1"; fi
}
fail() {
  if [ -n "$machine" ]; then
    printf 'failed\t%s\t%s\n' "$1" "$2"
  else
    printf 'Atlas install: %s\n' "$2" >&2
    if [ "$log" != /dev/null ] && [ -s "$log" ]; then
      printf 'The last lines of %s:\n' "$log" >&2
      tail -n 20 "$log" | sed 's/^/    /' >&2
    fi
  fi
  release_lock
  exit "$1"
}
# A program's own output goes to the log, never to the screen, and it never reads this script.
quietly() { "$@" </dev/null >>"$log" 2>&1; }

lock_dir=""
take_lock() {
  lock_dir="$install_dir/.lock"
  if ! mkdir "$lock_dir" 2>/dev/null; then
    other=$(cat "$lock_dir/pid" 2>/dev/null || true)
    if [ -n "$other" ] && kill -0 "$other" 2>/dev/null; then
      lock_dir=""
      fail 5 "another Atlas install is running (process $other); try again when it ends."
    fi
    rm -rf "$lock_dir"
    mkdir "$lock_dir" || { lock_dir=""; fail 1 "couldn't lock $install_dir."; }
  fi
  echo $$ >"$lock_dir/pid"
}
release_lock() {
  if [ -n "$lock_dir" ]; then rm -rf "$lock_dir"; lock_dir=""; fi
}

absolute_dir() { (cd "$1" 2>/dev/null && pwd -P); }

# The computer: macos or linux, and uv's name for it.
detect_system() {
  case "$(uname -s)" in
    Darwin) os=macos ;;
    Linux) os=linux ;;
    *) fail 4 "Atlas installs on a Mac or on Linux; this is $(uname -s)." ;;
  esac
  case "$(uname -m)" in
    arm64 | aarch64) arch=aarch64 ;;
    x86_64 | amd64) arch=x86_64 ;;
    *) fail 4 "Atlas runs on Apple silicon, Intel or ARM64 and x86-64 Linux; this is $(uname -m)." ;;
  esac
  if [ "$os" = macos ]; then uv_target="$arch-apple-darwin"; else uv_target="$arch-unknown-linux-gnu"; fi
  # The Linux app's name for the chip: its feed's folder.
  if [ "$arch" = aarch64 ]; then chip=arm64; else chip=x64; fi
}

check_programs() {
  missing=""
  for program in "$@"; do
    command -v "$program" >/dev/null 2>&1 || missing="$missing $program"
  done
  # A Mac without Apple's command line tools has a git that only offers to install them.
  if [ "$os" = macos ] && [ "$(command -v git 2>/dev/null)" = /usr/bin/git ] &&
    ! xcode-select -p >/dev/null 2>&1; then
    missing="$missing git"
  fi
  if ! command -v sha256sum >/dev/null 2>&1 && ! command -v shasum >/dev/null 2>&1; then
    missing="$missing shasum"
  fi
  [ -z "$missing" ] && return 0
  if [ "$os" = macos ]; then
    how="Install Apple's command line tools (run: xcode-select --install), then run this again."
  else
    how="Install them with your system's package manager (such as: sudo apt install${missing}), then run this again."
  fi
  fail 3 "Atlas needs${missing}, which this computer doesn't have. $how"
}

uv_sha256() {
  case "$1" in
    aarch64-apple-darwin) echo 4beaa9550f93ef7f0fc02f7c28c9c48cd61fe30db00f5ac8947e0a425c3fb282 ;;
    x86_64-apple-darwin) echo a9c3653245031304c50dd60ac0301bf6c112e12c38c32302a71d4fa6a63ba2cb ;;
    x86_64-unknown-linux-gnu) echo 7ac2ca0449c8d68dae9b99e635cd3bc9b22a4cb1de64b7c43716398447d42981 ;;
    aarch64-unknown-linux-gnu) echo 04792cac761c4a6ba78267f36f2af541b7f92196d42ac55d21d3ff6b0f5ab6a5 ;;
  esac
}
sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi
}

# The one way a pinned download is fetched: $1 downloaded to file $3 and kept only when its SHA-256
# is $2. Ends 1 when it didn't download and 2 when it isn't the one Atlas pins, for the caller to
# say with what it was getting.
fetch_pinned() {
  quietly curl -fsSL --retry 3 -o "$3" "$1" || return 1
  [ "$(sha256_of "$3")" = "$2" ] || return 2
}

# uv at the version Atlas pins, in Atlas's own folder; the user's own uv is never used or changed.
get_uv() {
  if [ -n "${ATLAS_INSTALL_UV:-}" ]; then
    uv=$ATLAS_INSTALL_UV
    return 0
  fi
  uv="$install_dir/uv/$UV_VERSION/uv"
  [ -x "$uv" ] && return 0
  say_step uv "Getting uv $UV_VERSION"
  scratch=$(mktemp -d "${TMPDIR:-/tmp}/atlas-install.XXXXXX") || fail 1 "couldn't make a temporary folder."
  url="https://github.com/astral-sh/uv/releases/download/$UV_VERSION/uv-$uv_target.tar.gz"
  fetch_pinned "$url" "$(uv_sha256 "$uv_target")" "$scratch/uv.tar.gz"
  case $? in
    1) fail 1 "couldn't download uv from $url." ;;
    2) fail 1 "the uv downloaded from $url isn't the one Atlas pins; nothing was installed." ;;
  esac
  quietly tar -xzf "$scratch/uv.tar.gz" -C "$scratch" || fail 1 "couldn't unpack uv."
  mkdir -p "$install_dir/uv/$UV_VERSION"
  mv "$scratch/uv-$uv_target/uv" "$uv" || fail 1 "couldn't put uv in $install_dir."
  rm -rf "$scratch"
}

in_code() { git -C "$code" -c core.hooksPath=/dev/null -c advice.detachedHead=false "$@"; }

# The code at `source`'s `ref` (its own default when none), fetched into the same folder each time.
get_code() {
  if [ -d "$code/.git" ]; then say_step code "Updating Atlas's code from $source"; else say_step code "Getting Atlas's code from $source"; fi
  mkdir -p "$code"
  [ -d "$code/.git" ] || quietly git init -q "$code" || fail 6 "couldn't make $code."
  if in_code remote get-url origin >/dev/null 2>&1; then
    quietly in_code remote set-url origin "$source"
  else
    quietly in_code remote add origin "$source"
  fi
  quietly in_code fetch --depth 1 origin "${ref:-HEAD}" ||
    fail 6 "couldn't fetch Atlas's code from $source${ref:+ at $ref}. Check the address, and that you can reach it."
  quietly in_code checkout -q --force --detach FETCH_HEAD || fail 6 "couldn't check out the fetched code in $code."
  say_note "Atlas $(in_code rev-parse --short HEAD)"
}

# shellcheck disable=SC2317 # reached through quietly
uv_env() {
  env -u VIRTUAL_ENV -u UV_PROJECT_ENVIRONMENT \
    UV_CACHE_DIR="$install_dir/cache" UV_PYTHON_INSTALL_DIR="$install_dir/python" \
    UV_PYTHON_PREFERENCE=only-managed UV_PYTHON_INSTALL_BIN=0 UV_NO_CONFIG=1 UV_NO_PROGRESS=1 \
    "$uv" "$@"
}

get_packages() {
  say_step packages "Installing Python and Atlas's packages (the first time takes a few minutes)"
  (cd "$code" && quietly uv_env sync --locked --no-dev --extra claude) ||
    fail 7 "couldn't install Atlas's packages."
  atlas="$code/.venv/bin/atlas"
  python="$code/.venv/bin/python"
  [ -x "$atlas" ] || fail 7 "the packages installed, but $atlas isn't there."
}

# The `atlas` command a terminal runs: a link in ~/.local/bin, where Claude Code and Codex put
# theirs, to the engine's own. An `atlas` there that isn't this link is the user's and stays.
command_link() { echo "$HOME/.local/bin/atlas"; }
own_command_link() {
  [ -L "$(command_link)" ] && [ "$(readlink "$(command_link)")" = "$install_dir/code/.venv/bin/atlas" ]
}

# Guarded, so a shell that reads this line and another file's puts ~/.local/bin on PATH once.
PATH_LINE='case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) export PATH="$HOME/.local/bin:$PATH" ;; esac'
PATH_SET_UP='^[[:space:]]*([^#[:space:]].*)?PATH=.*\.local/bin'

link_command() {
  link=$(command_link)
  if ! own_command_link; then
    if [ -e "$link" ] || [ -L "$link" ]; then
      say_note "Left $link: it isn't Atlas's own. Atlas's command is $atlas."
      return 0
    fi
    if ! { mkdir -p "$(dirname "$link")" && ln -s "$atlas" "$link"; }; then
      say_note "Couldn't link $link; Atlas's command is $atlas."
      return 0
    fi
  fi
  put_command_on_path
}

# A new terminal's PATH comes from its login shell's startup files, never from this script's: the
# app runs it with ~/.local/bin added. A Mac's Terminal starts zsh as a login shell, which reads
# all four of zsh's files; a login bash reads only the first of its three that exists.
put_command_on_path() {
  case "${SHELL:-}" in
    */zsh) login=.zprofile; read_too=".zshenv .zshrc .zlogin" ;;
    */bash)
      login=.profile
      [ -f "$HOME/.bash_login" ] && login=.bash_login
      [ -f "$HOME/.bash_profile" ] && login=.bash_profile
      read_too=""
      ;;
    *)
      say_note "Add ~/.local/bin to your PATH to use the atlas command."
      return 0
      ;;
  esac
  on_path=""
  for file in $login $read_too; do
    grep -Eq "$PATH_SET_UP" "$HOME/$file" 2>/dev/null && on_path=yes
  done
  if [ -z "$on_path" ]; then
    if ! printf "\n# The atlas command, from Atlas's installer\n%s\n" "$PATH_LINE" >>"$HOME/$login"; then
      say_note "Couldn't add ~/.local/bin to your PATH in ~/$login."
      return 0
    fi
    say_note "Added ~/.local/bin to your PATH in ~/$login."
  fi
  case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) new_terminal=yes ;; esac
}

# client.json's field `$1`, or another client file's ($2), or nothing: "self_hosted" reads as true
# or false.
client_field() {
  "$python" -c 'import json, sys
try:
    value = json.load(open(sys.argv[1])).get(sys.argv[2])
except Exception:
    value = None
print("" if value is None else str(value).lower() if isinstance(value, bool) else value)' "${2:-$client}" "$1" </dev/null 2>/dev/null
}

# Whether client file $1 names this computer's own engine: self-hosted, at a loopback address, as
# atlas connect and the desktop tell it (tests/this_computer_addresses.json). One at another
# address is the app's choice of Atlas on another computer.
names_this_engine() {
  "$python" -c 'import ipaddress, json, sys
from urllib.parse import urlsplit
fields = json.load(open(sys.argv[1]))
host = urlsplit(str(fields.get("server_url"))).hostname or ""
try:
    loopback = host == "localhost" or ipaddress.ip_address(host).is_loopback
except ValueError:
    loopback = False
sys.exit(0 if fields.get("self_hosted") is True and loopback else 1)' "$1" </dev/null 2>/dev/null
}

# Points client file $1 at this engine's $address; its token and other fields stay.
point_at_this_engine() {
  "$python" -c 'import json, os, sys
path, address = sys.argv[1], sys.argv[2]
fields = json.load(open(path))
fields["server_url"] = address
staged = path + ".install"
with open(os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
    json.dump(fields, file)
os.replace(staged, path)' "$1" "$address" </dev/null || fail 1 "couldn't point $1 at $address."
}

# The profile: made self-hosted the first time; one that exists keeps its data and keys. While the
# app here uses Atlas on another computer, client.json is that one's and stays, and the app keeps
# this computer's own aside in client-here.json, which follows this engine instead. engine_client
# names the file that holds this engine's token.
set_up_profile() {
  say_step profile "Setting up your Atlas profile in $atlas_home"
  mkdir -p "$atlas_home" && chmod 700 "$atlas_home"
  address="http://127.0.0.1:$port"
  client_here="$atlas_home/client-here.json"
  if [ -f "$client" ] && names_this_engine "$client"; then
    engine_client=$client
    say_note "Kept your profile: the app on this computer already connects to this engine."
    if [ "$(client_field server_url)" != "$address" ]; then
      point_at_this_engine "$client"
      say_note "The app now connects to $address."
    fi
  elif [ -f "$client" ] && [ "$(client_field self_hosted)" = true ] && [ -f "$client_here" ]; then
    engine_client=$client_here
    point_at_this_engine "$client_here"
    app_on_another=yes
    if [ "${os:-}" = macos ]; then this=Mac; else this=computer; fi
    say_note "Kept your profile. The app on this computer uses Atlas on another computer ($(client_field server_url)); Settings › Where Atlas runs › Use this $this switches it to this one."
  elif [ -f "$client" ] && { [ "$(client_field self_hosted)" != true ] || [ -f "$atlas_home/token.sha256" ]; }; then
    say_note "Kept your profile. The app on this computer still connects to $(client_field server_url)."
    app_elsewhere=yes
  elif [ -f "$atlas_home/token.sha256" ]; then
    say_note "Kept your profile, which already has a token; the app needs client.json to connect."
    app_elsewhere=yes
  else
    (cd "$atlas_home" && quietly env ATLAS_HOME="$atlas_home" "$atlas" setup --address "$address") ||
      fail 1 "couldn't set up the profile."
    engine_client=$client
    profile_made=yes
    say_note "Made a new profile; the app on this computer connects to $address."
  fi
}

# The Vault's key, made once and never replaced: what the Vault seals (the user's own AI key, a
# pasted Claude token, saved logins) and the sign-in files in credentials/ open only with it. On a
# Mac it is kept in the login Keychain, and the launch agent reads it from there
# (docs/adr/2026-12-04-sign-in-files-are-sealed-with-the-vault-key.md); elsewhere, and on a Mac
# whose Keychain won't take it (locked, over SSH), in the profile's key file (keys.env), as the
# server's ATLAS_VAULT_KEY is in /etc/atlas/keys.env.
make_vault_key() {
  keys="$atlas_home/keys.env"
  if [ "${os:-}" = macos ]; then
    keep_vault_key_in_keychain
  elif ! grep -q '^ATLAS_VAULT_KEY=.' "$keys" 2>/dev/null; then
    refuse_a_key_sealed_files_wont_open_with
    new_vault_key | file_vault_key || fail 1 "couldn't make your Vault's key in $keys."
    say_note "Made your Vault's key in $keys. Keep a copy: what your Vault holds opens only with it."
  fi
}

# A key file's Vault key moves to the Keychain only once the Keychain reads it back the same, and
# leaves keys.env only once the engine has started from the launch agent that reads the Keychain
# (`unfile_moved_vault_key`), so a key is never lost between the two, nor an update cut short. A
# Keychain key and a different one in keys.env both stay: the engine uses keys.env's, as it did
# before. A Keychain that can't be read (locked, over SSH, or the user pressed Deny) is never
# taken for one without a key: nothing is made or moved.
keep_vault_key_in_keychain() {
  account=$(keychain_account)
  if grep -q 'ATLAS_VAULT_KEY' "$keys" 2>/dev/null &&
    ! { [ "$(grep -c 'ATLAS_VAULT_KEY' "$keys")" = 1 ] && grep -q '^ATLAS_VAULT_KEY=[A-Za-z0-9_-]*=*$' "$keys"; }; then
    say_note "$keys holds more than one Vault key, or one in a form this script doesn't move, so it stays there; Atlas uses the last one."
    return 0
  fi
  filed=$(sed -n 's/^ATLAS_VAULT_KEY=//p' "$keys" 2>/dev/null)
  held=$(keychain_vault_key)
  case $? in
    0 | 44) ;;
    *) keychain_unread; return 0 ;;
  esac
  if [ -n "$held" ]; then
    if [ "$filed" = "$held" ]; then
      move_vault_key=yes
    elif [ -n "$filed" ]; then
      say_note "Your login Keychain and $keys hold different Vault keys; Atlas uses the one in $keys."
    fi
  elif [ -n "$filed" ]; then
    if keychain_takes "$filed"; then
      move_vault_key=yes
    else
      say_note "Your login Keychain didn't take your Vault's key, so it stays in $keys."
    fi
  else
    refuse_a_key_sealed_files_wont_open_with
    made=$(new_vault_key) || fail 1 "couldn't make your Vault's key."
    if keychain_takes "$made"; then
      say_note "Made your Vault's key in your login Keychain ($KEYCHAIN_SERVICE, account $account). Keep a copy: what your Vault holds opens only with it."
    else
      printf '%s' "$made" | file_vault_key || fail 1 "couldn't make your Vault's key in $keys."
      say_note "Made your Vault's key in $keys: your login Keychain didn't take it. Running this again moves it there."
    fi
  fi
  # The launch agent's shell reads keys.env first, so it is there even with nothing in it.
  [ -f "$keys" ] || (umask 077 && : >"$keys") || fail 1 "couldn't make $keys."
}

# The login Keychain couldn't be read. A key in keys.env, or the engine already running, keeps
# working as it is; a profile just made has nothing a new key in keys.env could shut. Any other
# profile stops here, as its key may be the one the Keychain holds.
keychain_unread() {
  if [ -n "$filed" ]; then
    say_note "Atlas couldn't read your login Keychain (it's locked, or access was denied), so your Vault's key stays in $keys and Atlas keeps using it."
    return 0
  fi
  if [ -n "$profile_made" ]; then
    refuse_a_key_sealed_files_wont_open_with
    new_vault_key | file_vault_key || fail 1 "couldn't make your Vault's key in $keys."
    say_note "Made your Vault's key in $keys: Atlas couldn't read your login Keychain. Running this again moves it there."
    return 0
  fi
  fail 1 "Atlas couldn't read your login Keychain (it's locked, or access was denied), so it left your Vault's key as it was. Unlock it, or run this in Terminal on the Mac itself rather than over SSH, and run it again."
}

# A profile whose credentials/ holds sealed sign-ins, or whose database holds what the Vault
# seals (a saved login, the user's own model key, a subscription's token, a secret), lost the key
# they were sealed with: restored on a new computer without it, or moved to another folder, whose
# login Keychain item is another. A new key would open none of them. install.ps1 refuses the same.
refuse_a_key_sealed_files_wont_open_with() {
  if ! grep -qs '"sealed"' "$atlas_home"/credentials/*.json; then
    case $("$python" -I -c "$VAULT_SEALED_CHECK" "$atlas_home/atlas.db" </dev/null 2>>"$log") in
      no) return 0 ;;
      yes) ;;
      *) fail 1 "couldn't read $atlas_home/atlas.db to check what your Vault holds, so no new Vault key was made." ;;
    esac
  fi
  words="$atlas_home holds sign-ins or Vault items sealed with a Vault key this computer doesn't have, so no new key was made. Put your old key back: add the line ATLAS_VAULT_KEY=<your old key> to $keys and run this again."
  [ "${os:-}" = macos ] &&
    words="$words On a Mac, your old key is in the login Keychain where this profile last ran, under $KEYCHAIN_SERVICE (Keychain Access shows it)."
  fail 1 "$words"
}

# Takes the moved key out of keys.env once the engine runs from the launch agent that reads the
# Keychain, and the Keychain still reads it back the same.
unfile_moved_vault_key() {
  [ -n "$move_vault_key" ] || return 0
  [ "$(keychain_vault_key)" = "$filed" ] || return 0
  unfile_vault_key
  say_note "Moved your Vault's key from $keys to your login Keychain."
}

# One login Keychain item per profile, so removing one profile never deletes the key another
# needs: the default profile (~/.atlas) keeps ATLAS_VAULT_KEY, any other adds a hash of its
# folder.
keychain_account() {
  place=$(absolute_dir "$atlas_home") || place=$atlas_home
  default=$(absolute_dir "$HOME/.atlas") || default="$HOME/.atlas"
  if [ "$place" = "$default" ]; then
    echo ATLAS_VAULT_KEY
  else
    echo "ATLAS_VAULT_KEY.$(printf '%s' "$place" | shasum -a 256 | cut -c1-16)"
  fi
}

# The profile's key from the login Keychain; exits as `security` does, 44 when it holds none.
keychain_vault_key() {
  security find-generic-password -s "$KEYCHAIN_SERVICE" -a "$account" -w 2>/dev/null </dev/null
}

# Whether the login Keychain now holds key $1: added through `security -i` from stdin, so the key
# is never in a process's arguments, then read back.
keychain_takes() {
  printf 'add-generic-password -U -s %s -a %s -w %s\n' "$KEYCHAIN_SERVICE" "$account" "$1" |
    security -i >/dev/null 2>&1
  [ "$(keychain_vault_key)" = "$1" ]
}

new_vault_key() {
  "$python" -c 'import base64, secrets
print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())' </dev/null
}

# Adds the key on stdin to keys.env as its ATLAS_VAULT_KEY line, keeping every other line.
file_vault_key() {
  "$python" -c 'import os, sys
path = sys.argv[1]
before = open(path, "rb").read() if os.path.exists(path) else b""
line = "ATLAS_VAULT_KEY=" + sys.stdin.read().strip() + "\n"
if before and not before.endswith(b"\n"):
    line = "\n" + line
descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
os.write(descriptor, line.encode())
os.fsync(descriptor)
os.close(descriptor)
os.chmod(path, 0o600)' "$keys"
}

# Removes keys.env's ATLAS_VAULT_KEY line, keeping every other line.
unfile_vault_key() {
  "$python" -c 'import os, sys
path = sys.argv[1]
before = open(path, "rb").read()
after = b"".join(l for l in before.splitlines(keepends=True) if not l.startswith(b"ATLAS_VAULT_KEY="))
staged = path + ".tmp"
descriptor = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
os.write(descriptor, after)
os.fsync(descriptor)
os.close(descriptor)
os.chmod(staged, 0o600)
os.replace(staged, path)' "$keys" </dev/null || fail 1 "couldn't take the Vault's key out of $keys."
}

# The IDs of Esoteria's desktop apps for Google and Microsoft, which only the signed Mac app carries
# (docs/adr/2026-12-04-the-signed-mac-app-carries-esoterias-desktop-app-ids.md), kept in keys.env
# where the engine reads them. Each given name replaces its own line; every other line stays.
# The LaunchAgent's shell sources the file, so an ID holding anything a shell reads as code is
# left out.
keep_esoteria_apps() {
  given=""
  for name in $ESOTERIA_APPS; do
    value=${!name:-}
    [ -n "$value" ] || continue
    case "$value" in
      *[!A-Za-z0-9._~-]*) printf 'Left out %s: a key file cannot hold it.\n' "$name" >>"$log" ;;
      *) given="$given $name" ;;
    esac
  done
  [ -n "$given" ] || return 0
  "$python" -c 'import os, sys
path, names = sys.argv[1], sys.argv[2:]
before = open(path, "rb").read() if os.path.exists(path) else b""
lines, placed = [], set()
for line in before.splitlines(keepends=True):
    name = line.split(b"=", 1)[0].decode(errors="replace")
    if name in names:
        if name in placed:
            continue
        placed.add(name)
        line = (name + "=" + os.environ[name] + "\n").encode()
    lines.append(line)
if lines and not lines[-1].endswith(b"\n"):
    lines[-1] += b"\n"
lines += [(name + "=" + os.environ[name] + "\n").encode() for name in names if name not in placed]
after = b"".join(lines)
if after == before:
    sys.exit(0)
staged = path + ".tmp"
descriptor = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
os.write(descriptor, after)
os.fsync(descriptor)
os.close(descriptor)
os.chmod(staged, 0o600)
os.replace(staged, path)' "$atlas_home/keys.env" $given </dev/null ||
    fail 1 "couldn't keep Esoteria's app IDs in $atlas_home/keys.env."
  printf 'Kept%s in keys.env.\n' "$given" >>"$log"
}

run_cloud_computer() {
  say_step cloud-computer "Starting Atlas's cloud computer in Docker"
  if ! command -v docker >/dev/null 2>&1 || ! quietly docker info; then
    say_note "Docker isn't running here, so the cloud computer didn't start. Start Docker and run this again."
    cloud_failed=yes
    return 0
  fi
  if (cd "$atlas_home" && quietly env ATLAS_HOME="$atlas_home" "$atlas" cloud-computer docker); then
    say_note "Atlas's cloud computer runs in Docker."
  else
    say_note "The cloud computer didn't start; install.log says why."
    cloud_failed=yes
  fi
}

# The PATH the engine runs with: the user's own, so it finds their Claude Code, Codex and Node,
# and the places those install to.
service_path() {
  path_out=""
  saved_ifs=$IFS
  IFS=:
  for dir in $PATH "$HOME/.local/bin" /opt/homebrew/bin /usr/local/bin /usr/bin /bin /usr/sbin /sbin; do
    case "$dir" in "" | *'"'* | *\\*) continue ;; esac
    case ":$path_out:" in *":$dir:"*) ;; *) path_out="${path_out:+$path_out:}$dir" ;; esac
  done
  IFS=$saved_ifs
  printf '%s' "$path_out"
}

# The address the engine listens on: every one of this computer's with --listen, so other computers
# reach it, else this computer's own only.
engine_host() { if [ -n "$listen" ]; then echo 0.0.0.0; else echo 127.0.0.1; fi; }

xml() { printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'; }

mac_plist() {
  agents="$HOME/Library/LaunchAgents"
  echo "$agents/$MAC_LABEL.plist"
}
mac_logs() { echo "$HOME/Library/Logs/Atlas"; }
linux_unit() { echo "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/$LINUX_UNIT"; }

# launchd and atlas-service never rotate a log, so each service runs through this: it becomes the
# service, keeping its process id and signals, and a reader it leaves behind writes what the
# service and its children say to log $1, moving it aside at 5 MB and keeping three old ones.
write_log_writer() {
  cat >"$install_dir/log-writer" <<'EOF'
"""Runs a command with its output in a log that stays within 20 MB, for scripts/install.sh.

  python -I log-writer <log> <command> [<argument>...]

It becomes the command, which keeps this process id, so launchd's and atlas-service's signals
reach it. A reader forked first ignores those signals and writes until the command and every
child holding its output have gone, so their last lines are kept."""

import os
import signal
import sys

LIMIT = 5 * 1024 * 1024
KEPT = 3


def rotate(log):
    for number in range(KEPT, 0, -1):
        try:
            os.replace(f"{log}.{number - 1}" if number > 1 else log, f"{log}.{number}")
        except FileNotFoundError:
            pass


def keep(reader, log):
    for stop in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(stop, signal.SIG_IGN)
    out = None
    while chunk := os.read(reader, 65536):
        try:
            if out is not None and os.fstat(out).st_size + len(chunk) > LIMIT:
                os.close(out)
                out = None
                rotate(log)
            if out is None:
                out = os.open(log, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            os.write(out, chunk)
        except OSError:
            pass  # A full disk loses these lines; the command still has somewhere to write.


log, command = sys.argv[1], sys.argv[2:]
reader, writer = os.pipe()
if os.fork() == 0:
    os.close(writer)
    keep(reader, log)
    os._exit(0)
os.close(reader)
os.dup2(writer, 1)
os.dup2(writer, 2)
os.close(writer)
os.execvp(command[0], command)
EOF
}

# The words that run a service through the log writer into log $1, one to a line.
logged_to() { printf '%s\n' "$python" -I "$install_dir/log-writer" "$1"; }

# Words one to a line, as a plist's strings.
plist_strings() { while IFS= read -r word; do printf '    <string>%s</string>\n' "$(xml "$word")"; done; }

write_mac_service() {
  plist=$(mac_plist)
  logs=$(mac_logs)
  mkdir -p "$(dirname "$plist")" "$logs"
  write_log_writer
  # launchd has no EnvironmentFile, and `launchctl print` shows a job's environment, so the plist
  # holds no key: a shell reads the profile's keys.env, and the Vault's key from the login
  # Keychain when keys.env has none, and then becomes the engine (exec), so launchd still holds
  # the engine's own process. With no Vault key it stops, and launchd starts it again. The log
  # writer becomes it too; launchd's own output path is the same log, for a shell or writer that
  # can't start to say why there.
  launcher='set -a && . "$0" && set +a && if [ -z "${ATLAS_VAULT_KEY:-}" ]; then'
  launcher="$launcher ATLAS_VAULT_KEY=\$(security find-generic-password -s $KEYCHAIN_SERVICE"
  launcher="$launcher -a $(keychain_account) -w) || { echo \"Atlas has no Vault key: none in"
  launcher="$launcher keys.env or the login Keychain.\" >&2; exit 78; }; export ATLAS_VAULT_KEY;"
  launcher="$launcher fi; exec \"\$@\""
  cat >"$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$MAC_LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/sh</string>
    <string>-c</string>
    <string>$(xml "$launcher")</string>
    <string>$(xml "$atlas_home/keys.env")</string>
$(logged_to "$logs/engine.log" | plist_strings)
    <string>$(xml "$atlas")</string>
    <string>serve</string>
    <string>--host</string>
    <string>$(engine_host)</string>
    <string>--port</string>
    <string>$port</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>ATLAS_HOME</key><string>$(xml "$atlas_home")</string>
    <key>PATH</key><string>$(xml "$(service_path)")</string>
  </dict>
  <key>WorkingDirectory</key><string>$(xml "$atlas_home")</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ExitTimeOut</key><integer>$MAC_EXIT_TIMEOUT</integer>
  <key>Umask</key><integer>63</integer>
  <key>StandardOutPath</key><string>$(xml "$logs/engine.log")</string>
  <key>StandardErrorPath</key><string>$(xml "$logs/engine.log")</string>
</dict>
</plist>
EOF
}

write_linux_unit() {
  unit=$(linux_unit)
  mkdir -p "$(dirname "$unit")"
  cat >"$unit" <<EOF
# Atlas's engine for this user, written by scripts/install.sh: the same \`atlas serve\` as the
# server's atlas-serve@.service, on $(engine_host), started at login and again whenever it stops.
[Unit]
Description=Atlas engine
After=network-online.target

[Service]
Environment="ATLAS_HOME=$atlas_home"
Environment="PATH=$(service_path)"
EnvironmentFile=$atlas_home/keys.env
WorkingDirectory=$atlas_home
ExecStart="$atlas" serve --host $(engine_host) --port $port
Restart=always
RestartSec=2
KillMode=mixed
TimeoutStopSec=120
WatchdogSec=5min
NotifyAccess=main
UMask=0077

[Install]
WantedBy=default.target
EOF
}

# Whether this login has a systemd user session to keep Atlas running: its manager answers. A
# container, WSL without systemd and a distribution with another init have none, so Atlas runs as
# processes the installer starts (atlas-service). su and sudo -u leave XDG_RUNTIME_DIR unset though
# the user's manager may run, as Hermes Agent found.
systemd_user_session() {
  command -v systemctl >/dev/null 2>&1 || return 1
  if [ -z "${XDG_RUNTIME_DIR:-}" ] && [ -O "/run/user/$(id -u)" ]; then
    export XDG_RUNTIME_DIR="/run/user/$(id -u)"
  fi
  case "$(systemctl --user is-system-running </dev/null 2>/dev/null)" in
    running | degraded | starting | initializing) return 0 ;;
  esac
  return 1
}

sh_quote() { printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"; }

autostart_entry() { echo "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/$MAC_LABEL.desktop"; }

# Without systemd, each service is a script in services/ that runs its command again two seconds
# after it stops, as the unit's Restart=always does.
write_engine_process() {
  mkdir -p "$install_dir/services"
  cat >"$install_dir/services/engine" <<EOF
#!/bin/sh
# Atlas's engine for this user, written by scripts/install.sh where there is no systemd user
# session: $LINUX_UNIT's \`atlas serve\` on $(engine_host), run again whenever it stops.
set -a && . $(sh_quote "$atlas_home/keys.env") && set +a
export ATLAS_HOME=$(sh_quote "$atlas_home") PATH=$(sh_quote "$(service_path)")
cd $(sh_quote "$atlas_home") || exit 1
umask 077
while :; do $(sh_quote "$atlas") serve --host $(engine_host) --port $port; sleep 2; done
EOF
  chmod 755 "$install_dir/services/engine"
}

write_chrome_process() {
  mkdir -p "$install_dir/services"
  cat >"$install_dir/services/chrome" <<EOF
#!/bin/sh
# Atlas's Chrome for this user, written by scripts/install.sh where there is no systemd user
# session: $CHROME_UNIT's command, run again whenever it stops.
export PATH=$(sh_quote "$(service_path)")
cd $(sh_quote "$atlas_home/atlas-chrome") || exit 1
umask 077
while :; do $(chrome_command | while IFS= read -r word; do printf '%s ' "$(sh_quote "$word")"; done); sleep 2; done
EOF
  chmod 755 "$install_dir/services/chrome"
}

# The command that starts and stops the services above: the installer's, a desktop login's
# (autostart_entry) and the user's after a restart, which the next steps name.
write_atlas_service() {
  write_log_writer
  {
    cat <<EOF
#!/bin/sh
# Starts or stops Atlas on this computer, which has no systemd user session to keep it running,
# written by scripts/install.sh: Atlas's Chrome and the engine, each in a session of its own, its
# process id in run/ and what it says in logs/, through log-writer, which keeps each log small.
#   atlas-service start [engine|chrome]   starts each that isn't running
#   atlas-service stop [engine|chrome]    stops each that is
here=$(sh_quote "$install_dir")
python=$(sh_quote "$python")
EOF
    cat <<'EOF'
cd / || exit 1

# The process id run/ holds for service $1 while that process is still the service: after a
# restart the number can belong to another program.
running() {
  pid=$(cat "$here/run/$1.pid" 2>/dev/null) || return 1
  case "$pid" in "" | *[!0-9]*) return 1 ;; esac
  [ -r "/proc/$pid/cmdline" ] || return 1
  tr '\0' '\n' 2>/dev/null <"/proc/$pid/cmdline" | grep -qxF "$here/services/$1" || return 1
  echo "$pid"
}

start() {
  [ -x "$here/services/$1" ] || return 0
  running "$1" >/dev/null && return 0
  mkdir -p "$here/run" "$here/logs"
  setsid "$python" -I "$here/log-writer" "$here/logs/$1.log" "$here/services/$1" \
    </dev/null >>"$here/logs/$1.log" 2>&1 &
  echo "$!" >"$here/run/$1.pid"
}

# Whether a process of group $1 still runs. A zombie doesn't: where the first process never reaps
# (a container started with `sleep infinity`), one that ended stays a zombie until the container
# does, and kill -0 still finds it.
group_runs() {
  group=$1
  for stat in /proc/[0-9]*/stat; do
    read -r line 2>/dev/null <"$stat" || continue
    # After the name in parentheses: state, parent, group.
    set -- ${line##*")"}
    [ "$3" = "$group" ] && [ "$1" != Z ] && return 0
  done
  return 1
}

# TERM to the service's whole session, and KILL to what is left after 130 seconds, the engine's
# time to finish its steps (TimeoutStopSec in atlas.service).
stop() {
  if pid=$(running "$1"); then
    kill -TERM "-$pid" 2>/dev/null
    tries=0
    while group_runs "$pid" && [ "$tries" -lt 1300 ]; do
      sleep 0.1
      tries=$((tries + 1))
    done
    kill -KILL "-$pid" 2>/dev/null
  fi
  rm -f "$here/run/$1.pid"
}

case "${1:-}" in
  start) for name in ${2:-chrome engine}; do start "$name"; done ;;
  stop) for name in ${2:-engine chrome}; do stop "$name"; done ;;
  *) echo "usage: $0 start|stop [engine|chrome]" >&2; exit 2 ;;
esac
EOF
  } >"$install_dir/atlas-service"
  chmod 755 "$install_dir/atlas-service"
}

# A desktop that runs the login entries in ~/.config/autostart starts Atlas at login.
write_autostart() {
  entry=$(autostart_entry)
  mkdir -p "$(dirname "$entry")"
  printf '%s\n' '[Desktop Entry]' 'Type=Application' 'Name=Atlas' \
    "Comment=Starts Atlas's engine and Atlas's Chrome when you log in" \
    "Exec=\"$install_dir/atlas-service\" start" 'Terminal=false' 'NoDisplay=true' \
    'X-GNOME-Autostart-enabled=true' >"$entry"
}

# Stops the processes an earlier run started without systemd and removes what starts them, for a
# run that hands Atlas to systemd and for --uninstall.
leave_processes() {
  [ -x "$install_dir/atlas-service" ] && quietly "$install_dir/atlas-service" stop
  rm -rf "$install_dir/atlas-service" "$install_dir/services" "$install_dir/run" \
    "$install_dir/log-writer" "$(autostart_entry)"
}

# Removes the units an earlier run gave systemd, which this login can't reach, so a systemd that
# comes back doesn't start a second Atlas beside the processes.
leave_systemd_units() {
  user_units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
  rm -f "$user_units/$LINUX_UNIT" "$user_units/$CHROME_UNIT" \
    "$user_units/default.target.wants/$LINUX_UNIT" "$user_units/default.target.wants/$CHROME_UNIT"
}

# bootout returns while the engine is still stopping, and until launchd has dropped the job it
# refuses to bootstrap the label again; it kills the engine once ExitTimeOut has passed.
stop_mac_service() {
  target="gui/$(id -u)/${1:-$MAC_LABEL}"
  quietly launchctl bootout "$target"
  deadline=$((SECONDS + MAC_EXIT_TIMEOUT + 10))
  while launchctl print "$target" >/dev/null 2>&1; do
    [ "$SECONDS" -lt "$deadline" ] || return 1
    sleep 0.2
  done
}

start_service() {
  say_step service "Starting the engine and keeping it running"
  if [ "$os" = macos ]; then
    write_mac_service
    domain="gui/$(id -u)"
    stop_mac_service ||
      fail 8 "the engine from before didn't stop within $((MAC_EXIT_TIMEOUT + 10)) seconds, so the new one couldn't start."
    quietly launchctl enable "$domain/$MAC_LABEL"
    quietly launchctl bootstrap "$domain" "$(mac_plist)" ||
      fail 8 "launchd wouldn't start the engine ($(mac_plist))."
  elif [ "$supervisor" = processes ]; then
    write_engine_process
    write_atlas_service
    quietly "$install_dir/atlas-service" stop engine
    quietly "$install_dir/atlas-service" start engine ||
      fail 8 "the engine couldn't be started ($install_dir/atlas-service)."
    write_autostart
  else
    write_linux_unit
    if ! { quietly systemctl --user daemon-reload &&
      quietly systemctl --user enable "$LINUX_UNIT" &&
      quietly systemctl --user restart "$LINUX_UNIT"; }; then
      fail 8 "systemd wouldn't start the engine ($(linux_unit))."
    fi
  fi
}

engine_log_tail() {
  if [ "$os" = macos ]; then
    tail -n 30 "$(mac_logs)/engine.log" >>"$log" 2>&1
  elif [ "$supervisor" = processes ]; then
    tail -n 30 "$install_dir/logs/engine.log" >>"$log" 2>&1
  else
    journalctl --user -u "$LINUX_UNIT" -n 30 --no-pager </dev/null >>"$log" 2>&1
  fi
}

# Up once /health answers: 200 with the token engine_client holds, any answer without one.
wait_for_engine() {
  token=""
  [ -n "$engine_client" ] && token=$(client_field token "$engine_client")
  tries=0
  while [ "$tries" -lt 120 ]; do
    if [ -n "$token" ]; then
      status=$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $token" "http://127.0.0.1:$port/health" 2>/dev/null)
      [ "$status" = 200 ] && return 0
    else
      status=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$port/health" 2>/dev/null)
      case "$status" in "" | 000) ;; *) return 0 ;; esac
    fi
    tries=$((tries + 1))
    sleep 1
  done
  engine_log_tail
  fail 8 "the engine started but didn't answer on 127.0.0.1:$port within two minutes."
}

get_mac_app() {
  for place in /Applications/Atlas.app "$HOME/Applications/Atlas.app"; do
    if [ -d "$place" ]; then
      app_place=$place
      return 0
    fi
  done
  [ -n "$no_app" ] && return 0
  say_step app "Downloading the Atlas app"
  scratch=$(mktemp -d "${TMPDIR:-/tmp}/atlas-app.XXXXXX") || return 0
  target=/Applications
  [ -w "$target" ] || target="$HOME/Applications"
  mkdir -p "$target"
  if quietly curl -fL --retry 3 -o "$scratch/Atlas.dmg" "$MAC_APP_URL" &&
    quietly hdiutil attach -nobrowse -readonly -mountpoint "$scratch/mounted" "$scratch/Atlas.dmg"; then
    if quietly codesign --verify --deep --strict "$scratch/mounted/Atlas.app" &&
      quietly ditto "$scratch/mounted/Atlas.app" "$target/Atlas.app"; then
      app_place="$target/Atlas.app"
    fi
    quietly hdiutil detach "$scratch/mounted"
  fi
  rm -rf "$scratch"
  [ -n "$app_place" ] || say_note "The app didn't download; get it from $MAC_APP_URL."
}

# A file's SHA-512 in base64, as the app's feed gives it (GNU coreutils: Linux only).
sha512_base64() {
  printf '%b' "$(sha512sum "$1" | cut -d' ' -f1 | sed 's/../\\x&/g')" | base64 | tr -d '\n'
}

# Whether file $1 carries the signature in $2 (base64, as the release writes it) from a key in
# LINUX_UPDATE_KEYS (docs/adr/2026-12-04-linux-updates-are-signed-by-esoterias-release-key.md).
signed_by_esoteria() {
  checking=$(mktemp -d "${TMPDIR:-/tmp}/atlas-keys.XXXXXX") || return 1
  # Each key in a file of its own: openssl reads one PEM block, skipping the lines around it.
  printf '%s\n' "$LINUX_UPDATE_KEYS" |
    awk -v dir="$checking" '/-----BEGIN PUBLIC KEY-----/ { n++ } n { print > (dir "/key" n ".pem") }'
  verified=1
  if base64 -d <"$2" >"$checking/signature" 2>/dev/null; then
    for key in "$checking"/key*.pem; do
      [ -f "$key" ] || continue
      if openssl pkeyutl -verify -pubin -inkey "$key" -rawin -in "$1" \
        -sigfile "$checking/signature" >/dev/null 2>&1; then
        verified=0
        break
      fi
    done
  fi
  rm -rf "$checking"
  return "$verified"
}

# The app on Linux: the AppImage the feed names for this chip, the one the app updates itself from
# (docs/adr/2026-12-03-atlas-ships-a-linux-appimage.md), kept only when Esoteria's release key
# signed the feed and the AppImage's SHA-512 is the feed's, then put in ~/Applications with an entry
# in the apps menu. A feed that doesn't download is a note; one that isn't Esoteria's stops here.
get_linux_app() {
  linux_app=$LINUX_APP_PLACE
  if [ -x "$linux_app" ]; then
    app_place=$linux_app
    return 0
  fi
  [ -n "$no_app" ] && return 0
  say_step app "Downloading the Atlas app"
  feed=latest-linux.yml
  [ "$chip" = arm64 ] && feed=latest-linux-arm64.yml
  scratch=$(mktemp -d "${TMPDIR:-/tmp}/atlas-app.XXXXXX") || return 0
  if quietly curl -fL --retry 3 -o "$scratch/feed.yml" "$LINUX_APP_FEEDS/$chip/$feed"; then
    # A release from before Linux feeds were signed has no signature beside its feed: Atlas is
    # installed and the app waits for a signed release.
    if ! quietly curl -fL --retry 3 -o "$scratch/feed.yml.sig" "$LINUX_APP_FEEDS/$chip/$feed.sig"; then
      rm -rf "$scratch"
      say_note "The newest Atlas app for Linux isn't signed yet, so it wasn't installed. Run this installer again after the next release to get it."
      return 0
    fi
    if ! signed_by_esoteria "$scratch/feed.yml" "$scratch/feed.yml.sig"; then
      rm -rf "$scratch"
      fail 1 "the Atlas app at $LINUX_APP_FEEDS/$chip isn't one Esoteria published (its signature doesn't match), so it wasn't installed. The engine is installed; try again later."
    fi
    name=$(sed -n 's/^path: *//p' "$scratch/feed.yml" | head -n 1 | tr -d "\"'")
    sum=$(sed -n 's/^sha512: *//p' "$scratch/feed.yml" | head -n 1 | tr -d "\"'")
    # A file beside the feed, never a path elsewhere.
    case "$name" in */* | .* | "") name="" ;; esac
    if [ -n "$name" ] && [ -n "$sum" ] &&
      quietly curl -fL --retry 3 -o "$scratch/Atlas.AppImage" "$LINUX_APP_FEEDS/$chip/$name"; then
      if [ "$(sha512_base64 "$scratch/Atlas.AppImage")" != "$sum" ]; then
        rm -rf "$scratch"
        fail 1 "the Atlas app downloaded from $LINUX_APP_FEEDS/$chip/$name isn't one Esoteria published (it isn't the file its signed feed names), so it wasn't installed. The engine is installed; try again later."
      fi
      mkdir -p "$HOME/Applications"
      chmod 755 "$scratch/Atlas.AppImage"
      mv -f "$scratch/Atlas.AppImage" "$linux_app"
      app_place=$linux_app
      add_to_apps_menu "$linux_app"
    fi
  fi
  rm -rf "$scratch"
  [ -n "$app_place" ] ||
    say_note "The app didn't download; get it from $LINUX_APP_FEEDS/$chip/Atlas-latest.AppImage."
}

# The apps menu's entry for the AppImage, with the icon it carries; its name and window class are
# the app's own (scripts/package-desktop.mjs), so the desktop matches its windows to it.
add_to_apps_menu() {
  shared="${XDG_DATA_HOME:-$HOME/.local/share}"
  icons="$shared/icons/hicolor/1024x1024/apps"
  unpacked=$(mktemp -d "${TMPDIR:-/tmp}/atlas-icon.XXXXXX") || return 0
  (cd "$unpacked" && quietly "$1" --appimage-extract 'usr/share/icons/hicolor/1024x1024/apps/*')
  for icon in "$unpacked"/squashfs-root/usr/share/icons/hicolor/1024x1024/apps/*.png; do
    [ -f "$icon" ] || continue
    mkdir -p "$icons"
    cp "$icon" "$icons/ai.esoteria.atlas.png"
    break
  done
  rm -rf "$unpacked"
  mkdir -p "$shared/applications"
  printf '%s\n' '[Desktop Entry]' 'Type=Application' 'Name=Atlas' 'Comment=Your sales agent' \
    "Exec=\"$1\" %U" 'Icon=ai.esoteria.atlas' 'StartupWMClass=ai.esoteria.atlas' \
    'Categories=Office;' 'Terminal=false' >"$shared/applications/ai.esoteria.atlas.desktop"
}

claude_code_found() {
  command -v claude >/dev/null 2>&1 && return 0
  for place in "$HOME/.local/bin/claude" "$HOME/.claude/local/claude" "$HOME/.npm-global/bin/claude" \
    /opt/homebrew/bin/claude /usr/local/bin/claude; do
    [ -x "$place" ] && return 0
  done
  return 1
}

# A profile whose chats already run on a model that works gets that said (`atlas model`) and no
# first install's steps.
next_steps() {
  runs_on=$(cd "$atlas_home" && env ATLAS_HOME="$atlas_home" "$atlas" model </dev/null 2>>"$log") || runs_on=""
  if [ -n "$runs_on" ]; then
    if [ -n "$machine" ]; then
      printf 'note\t%s\n' "$runs_on"
    else
      printf '\nAtlas is running on this computer at http://127.0.0.1:%s.\n%s %s\n' "$port" "$runs_on" "There's nothing more to do."
    fi
    return 0
  fi
  if [ -n "$machine" ]; then :; else printf '\nAtlas is running on this computer at http://127.0.0.1:%s.\n\nNext:\n' "$port"; fi
  if [ -n "$app_on_another" ]; then
    :
  elif [ "$os" = macos ]; then
    if [ -n "$app_place" ]; then
      say_next "Open Atlas ($app_place). It connects to this engine with no sign-in."
    else
      say_next "Get the Atlas app for Mac from $MAC_APP_URL, move it to Applications and open it. It connects to this engine with no sign-in."
    fi
  elif [ -n "$app_place" ]; then
    say_next "Open Atlas from your apps menu (or run $app_place). It connects to this engine with no sign-in."
  else
    say_next "Get the Atlas app for Linux from $LINUX_APP_FEEDS/$chip/Atlas-latest.AppImage, make it executable (chmod +x) and open it. It connects to this engine with no sign-in. For the app on another computer instead, run this command again with --listen and this computer's address on your network (curl … | bash -s -- --listen 192.168.1.20)."
  fi
  if [ -n "$app_elsewhere" ]; then
    say_next "Your profile was kept as it was, so the app doesn't connect to this engine yet. To connect it, run: ATLAS_HOME=$atlas_home $atlas setup --address http://127.0.0.1:$port (a token from before stops working)."
  fi
  if [ "$atlas_home" != "$HOME/.atlas" ]; then
    say_next "Your data is in $atlas_home, so start the app with ATLAS_HOME=$atlas_home for it to find this engine."
  fi
  if claude_code_found; then
    say_next "Choose a model: in Atlas, Settings › Model › Use my Claude subscription (Claude Code is installed; run claude once to sign in if you haven't)."
  else
    say_next "Choose a model: install Claude Code (curl -fsSL https://claude.ai/install.sh | bash), run claude once to sign in, then in Atlas choose Settings › Model › Use my Claude subscription."
  fi
  say_next "Or your ChatGPT plan: install Codex (curl -fsSL https://chatgpt.com/codex/install.sh | sh -s -- --release $CODEX_VERSION), run codex login, then Settings › Model › Use my ChatGPT subscription."
  if [ "$supervisor" = systemd ] && [ ! -e "/var/lib/systemd/linger/$(id -un)" ]; then
    say_next "To keep Atlas running while you're logged out, run: loginctl enable-linger $(id -un)"
  elif [ "$supervisor" = processes ]; then
    if [ -n "${XDG_CURRENT_DESKTOP:-}" ]; then
      say_next "Atlas starts when you log in to this desktop. If it isn't running, start it with: $install_dir/atlas-service start"
    else
      say_next "Nothing starts Atlas when this computer restarts, as it has no systemd user session. To start it then, run: $install_dir/atlas-service start"
    fi
    if [ -n "${WSL_DISTRO_NAME:-}" ] || grep -qi microsoft /proc/sys/kernel/osrelease 2>/dev/null; then
      say_next "On WSL, systemd keeps Atlas running: add a [boot] section with systemd=true to /etc/wsl.conf, run wsl --shutdown in Windows, then run this command again."
    fi
  fi
  [ -n "$new_terminal" ] && say_next "To use the atlas command, open a new terminal."
  say_next "Run this command again any time to update Atlas; your data stays."
}

# With --listen, the connect code the Atlas app on another computer takes (`atlas connect`). It is
# the key to this Atlas, so it goes to the terminal alone, never to install.log; a program reading
# --machine lines is given the command instead.
show_connect_code() {
  [ -n "$listen" ] || return 0
  reached="http://$listen:$port"
  how="atlas connect --address $reached"
  own_command_link || how="$atlas connect --address $reached"
  [ "$atlas_home" = "$HOME/.atlas" ] || how="ATLAS_HOME=$atlas_home $how"
  if [ -n "$machine" ]; then
    say_next "For the Atlas app on another computer, run $how and paste its code in that app."
    return 0
  fi
  printf '\n'
  if (cd "$atlas_home" && env ATLAS_HOME="$atlas_home" "$atlas" connect --address "$reached" </dev/null 2>>"$log"); then
    printf "If that computer can't reach it, let this computer's firewall take connections on port %s.\n" "$port"
  else
    say_next "The connect code for your other computers waits until the app on this computer connects to this engine. Then run: $how"
  fi
}

# Atlas's Chrome (.scratch/eso-621/spec.md): the cloud computer's own service run on this
# computer, browser only, headless on a profile of its own in $atlas_home/atlas-chrome, on
# 127.0.0.1:$chrome_port (choose_chrome_port) behind the key `atlas chrome set-up` makes. It
# starts before the engine, which reads its config line at start. A failure leaves the engine to run without it (exit 10).

# Chrome for Testing's build for this computer and its zip's SHA-256 (measured 2026-11-30).
# There is none for ARM64 Linux.
chrome_for_testing() {
  case "$os-$arch" in
    macos-aarch64) echo "mac-arm64 6caf16b007aafaf6d4a4db252262be8ebbf0d91a2af005257e388996dbe463d6" ;;
    macos-x86_64) echo "mac-x64 4529a2bdbea10cf69f79b8b0ff43a5a23e8dc8b033da85cbe873afb81855579a" ;;
    linux-x86_64) echo "linux64 59e3b43f8b3aaa292238fbdcfb36a93127debd53e212510dcdc2cc8812b4b57e" ;;
  esac
}

# Ubuntu 23.10 and later let only a program its AppArmor names make an unprivileged user
# namespace, which Chrome's sandbox needs: Chrome for Testing aborts there ("No usable sandbox!").
# Ubuntu names Google Chrome's own package, which also brings a setuid sandbox, so that starts.
# A container reads its host's setting, but its own rules decide: on such a host, Docker's
# defaults stop every Chrome's sandbox, and with --cap-add=SYS_ADMIN any Chrome's starts.
userns_restricted() {
  [ "$os" = linux ] && ! in_container &&
    [ "$(PATH="$PATH:/usr/sbin:/sbin" sysctl -n kernel.apparmor_restrict_unprivileged_userns 2>/dev/null)" = 1 ]
}

# Docker's and Podman's mark inside a container.
in_container() { [ -f "$system_root/.dockerenv" ] || [ -f "$system_root/run/.containerenv" ]; }

sandbox_stopped_it() { case "$chrome_said" in *sandbox*) return 0 ;; esac; return 1; }

# The problem chrome_said names: libraries the computer lacks (chrome_missing, each that ldd finds
# missing for the Chrome that said it, else the one Chrome named), or else Chrome's own words.
problem_chrome_said() {
  case "$chrome_said" in
    *"error while loading shared libraries"*)
      chrome_problem=libraries
      chrome_missing=$(ldd "$chrome_tried" 2>/dev/null |
        sed -n 's/^[[:space:]]*\([^[:space:]]*\) => not found.*/\1/p' | tr '\n' ' ')
      chrome_missing=${chrome_missing% }
      [ -n "$chrome_missing" ] ||
        chrome_missing=$(printf '%s\n' "$chrome_said" | sed -n 's/.*shared libraries: \([^:]*\):.*/\1/p')
      ;;
    *) chrome_problem=said ;;
  esac
}

# Ubuntu's Chromium is a snap (its chromium-browser a script that runs the snap), and a snap can't
# write Atlas's Chrome's profile in the hidden ~/.atlas.
snap_chrome() {
  case "$(readlink -f "$1" 2>/dev/null)" in /snap/* | */bin/snap) return 0 ;; esac
  [ "$(head -c 2 "$1" 2>/dev/null)" = '#!' ] && grep -q '/snap/' "$1" 2>/dev/null
}

# Whether Chrome $1 starts with its sandbox on: headless, on a throwaway profile, never with
# --no-sandbox, since Atlas browses pages nobody checked. chrome_said is this trial's: empty when
# it starts, else the line it stopped on (a fatal error, a missing sandbox, which Debian's Chromium
# says as an error, or a library it couldn't load), a missing sandbox's without Chrome's advice to
# turn it off; chrome_tried is the Chrome that said it. It runs in a subshell that writes no core
# file and keeps the shell's own "Aborted" line off the screen.
chrome_starts() {
  chrome_said=""
  trial=$(mktemp -d "${TMPDIR:-/tmp}/atlas-chrome-trial.XXXXXX") || return 1
  (
    ulimit -c 0
    timeout 60 "$1" --headless --no-first-run --user-data-dir="$trial/profile" --dump-dom about:blank
    exit $?
  ) </dev/null >"$trial/said" 2>&1
  started=$?
  cat "$trial/said" >>"$log"
  if [ "$started" -ne 0 ]; then
    chrome_tried=$1
    chrome_said=$(sed -n -e 's/^\[[^]]*:FATAL:[^]]*\] *//p' -e 's/^\[[^]]*:ERROR:[^]]*\] *\(No usable sandbox!\)/\1/p' \
      -e '/error while loading shared libraries/p' \
      "$trial/said" | tail -n 1 | sed 's/^\(No usable sandbox!\).*/\1/' | tr '\t' ' ' | cut -c1-300)
  fi
  rm -rf "$trial"
  return "$started"
}

# Sets chrome to the first installed Google Chrome or Chromium Atlas can use: never a snap, and
# on Linux only one that starts.
installed_chrome_found() {
  if [ "$os" = macos ]; then
    for place in "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
      "$HOME/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"; do
      [ -x "$place" ] && { chrome=$place; return 0; }
    done
    return 1
  fi
  for name in google-chrome-stable google-chrome chromium chromium-browser; do
    place=$(command -v "$name" 2>/dev/null) || continue
    snap_chrome "$place" && continue
    chrome_starts "$place" || continue
    chrome=$place
    return 0
  done
  return 1
}

# Unpacks zip $1 into folder $2 with unzip, or on Linux with none (a minimal Debian or Ubuntu)
# with Atlas's own Python, keeping each file's mode. A Mac always has unzip, which keeps the app
# bundle's links.
# shellcheck disable=SC2317 # reached through quietly
unpack_zip() {
  if command -v unzip >/dev/null 2>&1; then
    unzip -q "$1" -d "$2"
  else
    "$python" -I -c 'import os, sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as archive:
    for entry in archive.infolist():
        path = archive.extract(entry, sys.argv[2])
        mode = entry.external_attr >> 16 & 0o777
        if mode:
            os.chmod(path, mode)' "$1" "$2"
  fi
}

# Google Chrome for Linux from Google, for a computer whose AppArmor stops Chrome for Testing.
GOOGLE_CHROME_COMMAND="cd /tmp && curl -fLO https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb && sudo apt update && sudo apt install -y ./google-chrome-stable_current_amd64.deb"
CHROME_BLOCKED_WORDS="Atlas can't browse the web yet: this computer's security settings (AppArmor) stop the Chrome Atlas downloads from using its sandbox, and Atlas never browses without one. Install Google Chrome, which they let use it, with this command:"
CHROME_CANT_START_WORDS="Atlas can't browse the web yet: Atlas's Chrome can't start on this computer. Chrome said:"
CHROME_MISSING_WORDS="Atlas can't browse the web yet: it needs Google Chrome or Chromium on this computer and found none it can use."
CONTAINER_FLAGS="--cap-add=SYS_ADMIN (or --security-opt seccomp=unconfined)"

# How to get a Chrome where none is downloaded (ARM64 Linux), by the distribution: get_words for
# the terminal, get_fix for the app, and get_command, the command that does it where one fits.
# Debian's and Raspberry Pi OS's Chromium is their own package; Ubuntu's is a snap.
how_to_get_chrome() {
  distribution=$(. "$system_root/etc/os-release" 2>/dev/null && echo " ${ID:-} ${ID_LIKE:-} ")
  case "$distribution" in
    *" ubuntu "*)
      get_words="Ubuntu's own Chromium is a snap, which Atlas can't use, so install Google Chrome with this command:"
      get_fix="Install Google Chrome with the command Copy command copies, then run Atlas's install command again."
      get_command="cd /tmp && curl -fLO https://dl.google.com/linux/direct/google-chrome-stable_current_arm64.deb && sudo apt update && sudo apt install -y ./google-chrome-stable_current_arm64.deb"
      ;;
    *" debian "* | *" raspbian "*)
      get_words="Install Chromium with this command:"
      get_fix="Install Chromium with the command Copy command copies, then run Atlas's install command again."
      get_command="sudo apt update && sudo apt install -y chromium"
      ;;
    *)
      get_words="Install Google Chrome, or a Chromium that isn't a snap, with your system's package manager."
      get_fix="Install Google Chrome, or a Chromium that isn't a snap, with your system's package manager, then run Atlas's install command again."
      get_command=""
      ;;
  esac
}

# The Debian and Ubuntu packages that hold every library Chrome for Testing loads (ldd on it in a
# bare ubuntu:24.04, 2026-12-03), GTK for the window Take over shows, and fonts for the pages it
# draws. Debian 13 and Ubuntu 24.04 renamed those marked @ for 64-bit time (t64); the releases
# before kept the old names. Each list installed and started Chrome for Testing on its release
# (ubuntu:24.04, debian:bookworm).
CHROME_LIBRARY_PACKAGES="fonts-liberation libasound2@ libatk-bridge2.0-0@ libatk1.0-0@ libatspi2.0-0@ libcairo2 libcups2@ libdbus-1-3 libexpat1 libgbm1 libglib2.0-0@ libgtk-3-0@ libnspr4 libnss3 libpango-1.0-0 libx11-6 libxcb1 libxcomposite1 libxdamage1 libxext6 libxfixes3 libxkbcommon0 libxrandr2"
BEFORE_T64="stretch buster bullseye bookworm bionic focal jammy kinetic lunar mantic"
CHROME_LIBRARIES_WORDS="Atlas can't browse the web yet: Atlas's Chrome can't start, as this computer lacks libraries it needs."

# How to install the libraries Chrome lacks on this distribution: libraries_command, apt's command
# on Debian and Ubuntu and their derivatives (by the release they're built on), else nothing;
# as_root says to run it as root where there is no sudo (a bare container).
how_to_get_libraries() {
  libraries_command=""
  as_root=""
  release=$(. "$system_root/etc/os-release" 2>/dev/null &&
    echo " ${ID:-} ${ID_LIKE:-} /${UBUNTU_CODENAME:-${DEBIAN_CODENAME:-${VERSION_CODENAME:-}}}")
  case "$release" in *" debian "* | *" ubuntu "*) ;; *) return 0 ;; esac
  case " $BEFORE_T64 " in *" ${release##*/} "*) t64="" ;; *) t64=t64 ;; esac
  packages=$(echo "$CHROME_LIBRARY_PACKAGES" | sed "s/@/$t64/g")
  if command -v sudo >/dev/null 2>&1; then
    libraries_command="sudo apt-get update && sudo apt-get install -y $packages"
  else
    as_root=" as root"
    libraries_command="apt-get update && apt-get install -y $packages"
  fi
}

# Sets chrome to the Chrome the service runs: an installed one, else Chrome for Testing, fetched
# once. Where user namespaces are restricted none is fetched, since it couldn't start, and
# chrome_problem is blocked. On Linux the one chosen has started once (chrome_starts), so a Chrome
# that can't start here is said at install with Chrome's reason, or as blocked when its sandbox
# stopped it, never found by the user's first web ask; in a container, whose own settings stop
# every Chrome's sandbox alike, as contained, with nothing fetched after an installed one. Where
# Chrome for Testing has no build (ARM64 Linux), an installed Chrome's reason is the last word,
# and with none installed chrome_problem is missing.
get_chrome() {
  chrome=""
  chrome_said=""
  installed_chrome_found && return 0
  if in_container && sandbox_stopped_it; then
    chrome_problem=contained
    return 1
  fi
  build=$(chrome_for_testing)
  if [ -z "$build" ]; then
    [ -n "$chrome_said" ] || chrome_problem=missing
    return 1
  fi
  chrome_said=""
  if userns_restricted; then
    chrome_problem=blocked
    return 1
  fi
  platform=${build% *}
  folder="$install_dir/chrome/$CHROME_VERSION"
  if [ "$os" = macos ]; then
    chrome="$folder/chrome-$platform/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"
  else
    chrome="$folder/chrome-$platform/chrome"
  fi
  [ -x "$chrome" ] || fetch_chrome_for_testing || return 1
  [ "$os" = macos ] && return 0
  chrome_starts "$chrome" && return 0
  if sandbox_stopped_it; then
    if in_container; then chrome_problem=contained; else chrome_problem=blocked; fi
  fi
  return 1
}

# Fetches Chrome for Testing into $folder: unpacked beside it and moved in only once its zip
# matched the pinned SHA-256, so a folder that's there was checked.
fetch_chrome_for_testing() {
  if [ "$os" = macos ] && ! command -v unzip >/dev/null 2>&1; then
    say_note "Atlas's Chrome needs unzip, which this Mac doesn't have. Install Apple's command line tools, then run this again."
    return 1
  fi
  say_step chrome "Getting Chrome for Testing $CHROME_VERSION for Atlas (about 200 MB)"
  rm -rf "$folder" "$install_dir/chrome/".fetching.*
  mkdir -p "$install_dir/chrome" || return 1
  scratch=$(mktemp -d "$install_dir/chrome/.fetching.XXXXXX") || return 1
  url="https://storage.googleapis.com/chrome-for-testing-public/$CHROME_VERSION/$platform/chrome-$platform.zip"
  fetch_pinned "$url" "${build#* }" "$scratch/chrome.zip"
  fetched=$?
  if [ "$fetched" = 1 ]; then
    say_note "Chrome didn't download from $url."
  elif [ "$fetched" = 2 ]; then
    say_note "The Chrome downloaded from $url isn't the one Atlas pins, so none of it was kept."
  elif quietly unpack_zip "$scratch/chrome.zip" "$scratch/unpacked" &&
    mv "$scratch/unpacked" "$folder" && [ -x "$chrome" ]; then
    rm -rf "$scratch"
    return 0
  fi
  rm -rf "$scratch" "$folder"
  rmdir "$install_dir/chrome" 2>/dev/null
  return 1
}

chrome_plist() { echo "$HOME/Library/LaunchAgents/$CHROME_LABEL.plist"; }
chrome_unit() { echo "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/$CHROME_UNIT"; }

# The service's command, one word to a line. It names the Chrome chosen here, so the service never
# picks one of its own (a snap Chromium).
chrome_command() {
  printf '%s\n' "$code/cloud_computer/.venv/bin/cloud-computer" serve --this-computer \
    --data-dir "$atlas_home/atlas-chrome" --key-hash-file "$atlas_home/atlas-chrome/key.sha256" \
    --port "$chrome_port" --chrome "$chrome"
}

write_chrome_mac_service() {
  logs=$(mac_logs)
  mkdir -p "$(dirname "$(chrome_plist)")" "$logs"
  write_log_writer
  {
    cat <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$CHROME_LABEL</string>
  <key>ProgramArguments</key>
  <array>
EOF
    { logged_to "$logs/chrome.log" && chrome_command; } | plist_strings
    cat <<EOF
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>$(xml "$(service_path)")</string>
  </dict>
  <key>WorkingDirectory</key><string>$(xml "$atlas_home/atlas-chrome")</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ExitTimeOut</key><integer>$MAC_EXIT_TIMEOUT</integer>
  <key>Umask</key><integer>63</integer>
  <key>StandardOutPath</key><string>$(xml "$logs/chrome.log")</string>
  <key>StandardErrorPath</key><string>$(xml "$logs/chrome.log")</string>
</dict>
</plist>
EOF
  } >"$(chrome_plist)"
}

# The display variables go in only when this login has them, so Take over can show a window.
write_chrome_linux_unit() {
  unit=$(chrome_unit)
  mkdir -p "$(dirname "$unit")"
  {
    cat <<EOF
# Atlas's Chrome for this user, written by scripts/install.sh: the cloud computer's own service,
# browser only, on 127.0.0.1, started before the engine, at login and again whenever it stops.
[Unit]
Description=Atlas's Chrome
Before=$LINUX_UNIT

[Service]
Environment="PATH=$(service_path)"
EOF
    for name in DISPLAY XAUTHORITY WAYLAND_DISPLAY; do
      [ -z "${!name:-}" ] || printf 'Environment="%s=%s"\n' "$name" "${!name}"
    done
    cat <<EOF
WorkingDirectory=$atlas_home/atlas-chrome
ExecStart=$(chrome_command | sed 's/.*/"&"/' | tr '\n' ' ' | sed 's/ $//')
Restart=always
RestartSec=2
UMask=0077

[Install]
WantedBy=default.target
EOF
  } >"$unit"
}

start_chrome_service() {
  if [ "$os" = macos ]; then
    write_chrome_mac_service
    stop_mac_service "$CHROME_LABEL" || return 1
    quietly launchctl enable "gui/$(id -u)/$CHROME_LABEL"
    quietly launchctl bootstrap "gui/$(id -u)" "$(chrome_plist)"
  elif [ "$supervisor" = processes ]; then
    write_chrome_process
    write_atlas_service
    quietly "$install_dir/atlas-service" stop chrome
    quietly "$install_dir/atlas-service" start chrome
  else
    write_chrome_linux_unit
    quietly systemctl --user daemon-reload &&
      quietly systemctl --user enable "$CHROME_UNIT" &&
      quietly systemctl --user restart "$CHROME_UNIT"
  fi
}

# What answers on 127.0.0.1:$1: "ours" when this profile's own Atlas's Chrome does, "none" when
# nothing listens there (curl's 7), else "other". Ours has this profile's key and its /activity
# answers 200 to that key and 401 to no key and to a wrong one, as every Atlas's Chrome refuses a
# caller without its key. Another user's Atlas's Chrome refuses this key, a program that answers
# every request with 200 gives no 401, one that takes any key takes the wrong one, and one that
# answers no HTTP within 5 s gives 000.
chrome_at() {
  chrome_key=$(cat "$atlas_home/credentials/atlas-chrome.key" 2>/dev/null)
  chrome_keyed=$(activity_status "$1" -H "Authorization: Bearer $chrome_key")
  if [ $? = 7 ]; then
    echo none
  elif [ -n "$chrome_key" ] && [ "$chrome_keyed" = 200 ] && [ "$(activity_status "$1")" = 401 ] &&
    [ "$(activity_status "$1" -H "Authorization: Bearer not-$chrome_key")" = 401 ]; then
    echo ours
  else
    echo other
  fi
}

# The HTTP status 127.0.0.1:$1's /activity answers, given curl's options after $1, with curl's
# exit code.
activity_status() {
  curl -s -o /dev/null -w '%{http_code}' --max-time 5 "${@:2}" "http://127.0.0.1:$1/activity" 2>/dev/null
}

# Sets chrome_port to where Atlas's Chrome listens: the port this install chose before, else
# $CHROME_PORT, or, while that is the engine's port or any program but this profile's own Chrome
# listens there (another user's Atlas's Chrome among them), the next one, remembered in the
# settings.
choose_chrome_port() {
  wanted=${saved_chrome_port:-$CHROME_PORT}
  chrome_port=$wanted
  while [ "$chrome_port" -lt $((wanted + 100)) ]; do
    if [ "$chrome_port" != "$port" ]; then
      case "$(chrome_at "$chrome_port")" in none | ours) break ;; esac
    fi
    chrome_port=$((chrome_port + 1))
  done
  if [ "$wanted" = "$port" ]; then
    say_note "Atlas's engine has port $wanted, so Atlas's Chrome listens on $chrome_port."
  elif [ "$chrome_port" != "$wanted" ]; then
    say_note "Another program on this computer has port $wanted, so Atlas's Chrome listens on $chrome_port."
  fi
}

# Up once this profile's own Atlas's Chrome answers on its port (chrome_at), so a program that
# took the port first never passes for it.
wait_for_chrome() {
  tries=0
  while [ "$tries" -lt 30 ]; do
    [ "$(chrome_at "$chrome_port")" = ours ] && return 0
    tries=$((tries + 1))
    sleep 1
  done
  if [ "$os" = macos ]; then
    tail -n 30 "$(mac_logs)/chrome.log" >>"$log" 2>&1
  elif [ "$supervisor" = processes ]; then
    tail -n 30 "$install_dir/logs/chrome.log" >>"$log" 2>&1
  else
    journalctl --user -u "$CHROME_UNIT" -n 30 --no-pager </dev/null >>"$log" 2>&1
  fi
  return 1
}

run_atlas_chrome() {
  say_step chrome "Setting up Atlas's own Chrome on this computer"
  choose_chrome_port
  write_settings
  if (cd "$code/cloud_computer" && quietly uv_env sync --locked --no-dev) &&
    [ -x "$code/cloud_computer/.venv/bin/cloud-computer" ] &&
    get_chrome &&
    (cd "$atlas_home" && quietly env ATLAS_HOME="$atlas_home" "$atlas" chrome set-up --port "$chrome_port") &&
    start_chrome_service && wait_for_chrome; then
    say_note "Atlas's Chrome runs hidden on this computer, with its own profile in $atlas_home/atlas-chrome."
  else
    [ -n "$chrome_problem" ] || [ -z "$chrome_said" ] || problem_chrome_said
    describe_chrome_problem
    say_note "$problem_words"
    [ -z "$problem_detail" ] || say_note "    $problem_detail"
    [ -z "$problem_after" ] || say_note "$problem_after"
    chrome_failed=yes
  fi
  [ -n "$chrome_failed" ] || return 0
  serving=$(service_chrome)
  if [ -n "$serving" ] && ! still_runs "$serving"; then stop_atlas_chrome; fi
}

# The Chrome Atlas's Chrome's service names (its --chrome), as this run left it, or nothing when
# there is no service.
service_chrome() {
  if [ "$os" = macos ]; then
    [ -f "$(chrome_plist)" ] &&
      sed -n '/<string>--chrome<\/string>/{n;s/.*<string>\(.*\)<\/string>.*/\1/p;}' "$(chrome_plist)"
  elif [ "$supervisor" = processes ]; then
    [ -f "$install_dir/services/chrome" ] &&
      sed -n "s/.*'--chrome' '\([^']*\)'.*/\1/p" "$install_dir/services/chrome"
  else
    [ -f "$(chrome_unit)" ] && sed -n 's/^ExecStart=.*"--chrome" "\([^"]*\)".*/\1/p' "$(chrome_unit)"
  fi
  return 0
}

# Whether Chrome $1 can still run here: there, and on Linux it starts (chrome_starts), keeping
# this run's chrome_said for exit 10's words.
still_runs() {
  [ -x "$1" ] || return 1
  [ "$os" = macos ] && return 0
  said=$chrome_said
  chrome_starts "$1"
  runs=$?
  chrome_said=$said
  return "$runs"
}

# A run that fails to set Atlas's Chrome up while its service names a Chrome that can no longer
# run (Google Chrome removed since) takes that service away, so nothing serves from a Chrome
# that's gone, and points the engine at no Atlas's Chrome (`atlas chrome off`), as a first install
# whose Chrome failed leaves it; --no-browser does too, service or none. A service whose Chrome
# still runs (a download or a set-up that failed this once, or a service this run just set up that
# was slow to answer) stays for systemd or launchd to retry. The profile and key stay, so a run
# once Chrome works sets it up again with the user's sign-ins.
stop_atlas_chrome() {
  remove_atlas_chrome
  (cd "$atlas_home" && quietly env ATLAS_HOME="$atlas_home" "$atlas" chrome off) ||
    fail 1 "couldn't point the engine away from Atlas's Chrome (atlas chrome off failed)."
}

# Its service goes; its profile (the user's sign-ins) and key stay with the data.
remove_atlas_chrome() {
  if [ "$os" = macos ]; then
    [ -f "$(chrome_plist)" ] || return 0
    quietly launchctl bootout "gui/$(id -u)/$CHROME_LABEL"
    rm -f "$(chrome_plist)"
    return 0
  fi
  if [ -f "$(chrome_unit)" ]; then
    quietly systemctl --user disable --now "$CHROME_UNIT"
    rm -f "$(chrome_unit)"
    quietly systemctl --user daemon-reload
  fi
  if [ -f "$install_dir/services/chrome" ]; then
    quietly "$install_dir/atlas-service" stop chrome
    rm -f "$install_dir/services/chrome"
  fi
}

# What exit 10 says for chrome_problem: problem_words, problem_detail (a command or Chrome's own
# line) and problem_after in the terminal; problem_line on the machine line; problem_why and
# problem_fix for the app; problem_command, the command that fixes it where one does.
describe_chrome_problem() {
  problem_command=""
  problem_after="Then run this again, and Atlas uses it."
  case "$chrome_problem" in
    blocked)
      problem_words=$CHROME_BLOCKED_WORDS
      problem_command=$GOOGLE_CHROME_COMMAND
      problem_why="AppArmor blocks its Chrome"
      problem_fix="This computer's security settings (AppArmor) stop the Chrome Atlas downloads from using its sandbox, and Atlas never browses without one. Install Google Chrome with the command Copy command copies, then run Atlas's install command again."
      ;;
    missing)
      how_to_get_chrome
      problem_words="$CHROME_MISSING_WORDS $get_words"
      problem_command=$get_command
      problem_why="it found no Chrome or Chromium it can use"
      problem_fix=$get_fix
      ;;
    contained)
      problem_words="Atlas can't browse the web yet: this container stops Chrome from using its sandbox, and Atlas never browses without one. Give the container $CONTAINER_FLAGS when you start it, then run this again."
      problem_after=""
      problem_why="its container stops Chrome's sandbox"
      problem_fix="Give Atlas's container $CONTAINER_FLAGS when you start it, then run Atlas's install command again."
      ;;
    libraries)
      how_to_get_libraries
      problem_why="this computer lacks libraries its Chrome needs"
      if [ -z "$libraries_command" ]; then
        problem_words="$CHROME_LIBRARIES_WORDS Install the packages that have them with your system's package manager:"
        problem_detail=$chrome_missing
        problem_line="$problem_words $chrome_missing"
        problem_fix="Install the packages that have these libraries with your system's package manager, then run Atlas's install command again: $chrome_missing"
        return 0
      fi
      problem_words="$CHROME_LIBRARIES_WORDS Install them$as_root with this command:"
      problem_command=$libraries_command
      problem_fix="Install them$as_root with the command Copy command copies, then run Atlas's install command again."
      ;;
    said)
      problem_words=$CHROME_CANT_START_WORDS
      problem_detail=$chrome_said
      problem_after="Fix that, then run this again."
      problem_line="$CHROME_CANT_START_WORDS $chrome_said"
      problem_why="its Chrome can't start. Chrome said: $chrome_said"
      problem_fix="Fix what Chrome said, then run Atlas's install command again."
      return 0
      ;;
    *)
      problem_words="Atlas's Chrome didn't start, so Atlas can't browse the web yet; install.log says why. Run this again to try once more."
      problem_detail=""
      problem_after=""
      problem_line="Atlas's Chrome didn't start, so Atlas can't browse the web yet."
      problem_why="its Chrome didn't start"
      problem_fix="Run Atlas's install command again to try once more: install.log says why."
      return 0
      ;;
  esac
  problem_detail=$problem_command
  problem_line=$problem_words
}

# The machine line carries the words the app shows, and the command when one fixes it. Atlas keeps
# why for the health line (`atlas chrome cant-start`) until its Chrome is set up again.
exit_chrome_failed() {
  describe_chrome_problem
  note_chrome_cant_start "$problem_why" "$problem_fix" "$problem_command"
  if [ -n "$machine" ]; then
    printf 'failed\t10\t%s' "$problem_line"
    [ -z "$problem_command" ] || printf '\t%s' "$problem_command"
    printf '\n'
  fi
  exit 10
}

note_chrome_cant_start() {
  (cd "$atlas_home" && quietly env ATLAS_HOME="$atlas_home" "$atlas" chrome cant-start --why "$1" --fix "$2" --run "${3:-}")
}

read_settings() {
  saved_source=""
  saved_ref=""
  saved_port=""
  saved_browser=""
  saved_chrome_port=""
  saved_listen=""
  [ -f "$install_dir/settings" ] || return 0
  while IFS='=' read -r key value; do
    case "$key" in
      source) saved_source=$value ;;
      ref) saved_ref=$value ;;
      port) saved_port=$value ;;
      browser) saved_browser=$value ;;
      chrome_port) saved_chrome_port=$value ;;
      listen) saved_listen=$value ;;
    esac
  done <"$install_dir/settings"
}

write_settings() {
  printf 'source=%s\nref=%s\nport=%s\nbrowser=%s\nlisten=%s\n' "$source" "$ref" "$port" "$browser" "$listen" >"$install_dir/settings"
  [ -z "$chrome_port" ] || printf 'chrome_port=%s\n' "$chrome_port" >>"$install_dir/settings"
}

install() {
  check_programs git curl tar
  # The Linux app is taken only once openssl has checked its feed's signature.
  [ "$os" = linux ] && [ -z "$no_app" ] && [ ! -x "$LINUX_APP_PLACE" ] && check_programs openssl
  if [ "$os" = macos ]; then
    check_programs launchctl
  elif systemd_user_session; then
    supervisor=systemd
  else
    supervisor=processes
    check_programs setsid
  fi
  mkdir -p "$install_dir" || fail 1 "couldn't make $install_dir."
  touch "$install_dir/.atlas-install"
  take_lock
  log="$install_dir/install.log"
  : >"$log"
  read_settings
  if [ -n "$from" ]; then
    source=$from
    case "$source" in *://* | *@*:*) ;; *) [ -d "$source" ] && source=$(absolute_dir "$source") ;; esac
    ref=$ref_flag
  else
    source=${saved_source:-$DEFAULT_SOURCE}
    ref=${ref_flag:-$saved_ref}
  fi
  port=${port_flag:-${saved_port:-$DEFAULT_PORT}}
  browser=${browser_flag:-${saved_browser:-yes}}
  case "$listen_given" in yes) listen=$listen_flag ;; no) listen="" ;; *) listen=$saved_listen ;; esac
  chrome_port=$saved_chrome_port
  code="$install_dir/code"
  client="$atlas_home/client.json"

  get_uv
  get_code
  get_packages
  link_command
  write_settings
  set_up_profile
  make_vault_key
  keep_esoteria_apps
  [ "$cloud_computer" = docker ] && run_cloud_computer
  [ "$supervisor" = systemd ] && leave_processes
  [ "$supervisor" = processes ] && leave_systemd_units
  if [ "$browser" = yes ]; then run_atlas_chrome; else stop_atlas_chrome; fi
  start_service
  wait_for_engine
  if [ -n "$listen" ]; then
    say_note "The engine answers on $listen:$port, and on this computer at 127.0.0.1:$port."
  else
    say_note "The engine answers on 127.0.0.1:$port."
  fi
  unfile_moved_vault_key
  if [ "$os" = macos ]; then get_mac_app; else get_linux_app; fi
  next_steps
  show_connect_code
  release_lock
  if [ -n "$cloud_failed" ]; then
    [ -n "$machine" ] && printf 'failed\t9\t%s\n' "the cloud computer didn't start"
    exit 9
  fi
  [ -n "$chrome_failed" ] && exit_chrome_failed
  [ -n "$machine" ] && printf 'done\thttp://127.0.0.1:%s\n' "$port"
  exit 0
}

uninstall() {
  log=$(mktemp "${TMPDIR:-/tmp}/atlas-uninstall.XXXXXX")
  say_step service "Stopping the engine and removing its service"
  if [ "$os" = macos ]; then
    quietly launchctl bootout "gui/$(id -u)/$MAC_LABEL"
    rm -f "$(mac_plist)"
    rm -rf "$(mac_logs)"
  else
    if [ -f "$(linux_unit)" ]; then
      quietly systemctl --user disable --now "$LINUX_UNIT"
      rm -f "$(linux_unit)"
      quietly systemctl --user daemon-reload
    fi
    leave_processes
  fi
  remove_atlas_chrome
  if command -v docker >/dev/null 2>&1 && quietly docker container inspect atlas-cloud-computer; then
    say_step cloud-computer "Removing Atlas's cloud computer from Docker"
    quietly docker rm -f atlas-cloud-computer
    [ -n "$remove_data" ] && quietly docker volume rm atlas-cloud-computer-data
  fi
  say_step code "Removing Atlas's code"
  own_command_link && rm -f "$(command_link)"
  if [ -f "$install_dir/.atlas-install" ]; then
    rm -rf "$install_dir"
  elif [ -e "$install_dir" ]; then
    say_note "Left $install_dir: it isn't a folder this script made."
  fi
  if [ -n "$remove_data" ]; then
    say_step data "Deleting your Atlas data in $atlas_home"
    case "$atlas_home" in
      "" | / | "$HOME" | "$HOME/") fail 1 "won't delete $atlas_home." ;;
    esac
    [ "$os" = macos ] && account=$(keychain_account)
    rm -rf "$atlas_home"
    if [ "$os" = macos ]; then
      quietly security delete-generic-password -s "$KEYCHAIN_SERVICE" -a "$account"
    fi
  elif [ -d "$atlas_home" ]; then
    say_note "Your data stays in $atlas_home. Run with --uninstall --remove-data to delete it."
  fi
  [ "$os" = macos ] && [ -d /Applications/Atlas.app ] &&
    say_note "The Atlas app is still in Applications; drag it to the Bin to remove it."
  if [ "$os" = linux ]; then
    shared="${XDG_DATA_HOME:-$HOME/.local/share}"
    rm -f "$shared/applications/ai.esoteria.atlas.desktop" \
      "$shared/icons/hicolor/1024x1024/apps/ai.esoteria.atlas.png"
    [ -f "$HOME/Applications/Atlas.AppImage" ] &&
      say_note "The Atlas app is still in ~/Applications; delete Atlas.AppImage to remove it."
  fi
  rm -f "$log"
  [ -n "$machine" ] && printf 'done\tuninstalled\n'
  exit 0
}

main() {
  from=""
  ref_flag=""
  port_flag=""
  cloud_computer=""
  no_app=""
  browser_flag=""
  listen_flag=""
  listen_given=""
  mode=install
  remove_data=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --from | --ref | --port | --cloud-computer | --listen)
        [ $# -ge 2 ] || { usage >&2; exit 2; }
        case "$1" in
          --from) from=$2 ;;
          --ref) ref_flag=$2 ;;
          --port) port_flag=$2 ;;
          --cloud-computer) cloud_computer=$2 ;;
          --listen) listen_flag=$2; listen_given=yes ;;
        esac
        shift 2
        ;;
      --no-app) no_app=yes; shift ;;
      --no-browser) browser_flag=no; shift ;;
      --browser) browser_flag=yes; shift ;;
      --no-listen) listen_given=no; shift ;;
      --machine) machine=yes; shift ;;
      --uninstall) mode=uninstall; shift ;;
      --remove-data) remove_data=yes; shift ;;
      -h | --help) usage; exit 0 ;;
      *) printf 'Atlas install: %s is not a flag it knows.\n' "$1" >&2; usage >&2; exit 2 ;;
    esac
  done
  case "$port_flag" in "" | [1-9] | [1-9][0-9] | [1-9][0-9][0-9] | [1-9][0-9][0-9][0-9] | [1-9][0-9][0-9][0-9][0-9]) ;;
    *) printf 'Atlas install: --port takes a number.\n' >&2; exit 2 ;;
  esac
  if [ "$listen_given" = yes ]; then
    case "$listen_flag" in "" | [.-]* | *[!A-Za-z0-9.-]*)
      printf "Atlas install: --listen takes this computer's address on your network or Tailscale, such as 192.168.1.20 or a host name, with no http:// or port.\n" >&2
      exit 2 ;;
    esac
  fi
  case "$cloud_computer" in "" | docker) ;;
    *) printf 'Atlas install: --cloud-computer takes docker.\n' >&2; exit 2 ;;
  esac
  if [ -n "$remove_data" ] && [ "$mode" != uninstall ]; then
    printf 'Atlas install: --remove-data goes with --uninstall.\n' >&2
    exit 2
  fi
  [ -n "${HOME:-}" ] || { printf 'Atlas install: HOME is not set.\n' >&2; exit 4; }
  atlas_home=${ATLAS_HOME:-$HOME/.atlas}
  # Where this computer's own files are read from (its distribution, a container's mark): / but in
  # the installer's tests.
  system_root=${ATLAS_INSTALL_SYSTEM_ROOT:-}
  install_dir=${ATLAS_INSTALL_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/atlas}
  app_elsewhere=""
  app_on_another=""
  engine_client=""
  app_place=""
  profile_made=""
  move_vault_key=""
  cloud_failed=""
  chrome_failed=""
  chrome_problem=""
  chrome_said=""
  chrome_tried=""
  chrome_missing=""
  chrome=""
  new_terminal=""
  supervisor=""
  detect_system
  if [ "$mode" = uninstall ]; then uninstall; else install; fi
}

# Everything above is only definitions, so a download cut short runs nothing. Read with `.`, as
# the Docker image's start reads it for its steps (scripts/docker/start.sh), it runs nothing either.
return 0 2>/dev/null || main "$@"
