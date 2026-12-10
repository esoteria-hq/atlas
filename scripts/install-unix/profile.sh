# The user's profile (client.json, the Vault's key in keys.env or a Mac's login Keychain,
# Esoteria's app IDs in keys.env) and the install's own settings.

ESOTERIA_APPS="GOOGLE_DESKTOP_CLIENT_ID GOOGLE_DESKTOP_CLIENT_SECRET MS_DESKTOP_CLIENT_ID SLACK_DESKTOP_CLIENT_ID LINEAR_DESKTOP_CLIENT_ID ATLAS_GITHUB_DESKTOP_CLIENT_ID"
KEYCHAIN_SERVICE=ai.esoteria.atlas
# Prints yes when the profile's database (its path the one argument) holds anything sealed with
# the Vault's key, no when it doesn't or doesn't exist yet. install.ps1 runs the same line.
VAULT_SEALED_CHECK='import sqlite3, sys; from pathlib import Path; from atlas.store import vault; db = Path(sys.argv[1]); print("yes" if db.exists() and vault.holds_sealed(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) else "no")'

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
  status=$?
  if [ "$status" -ne 0 ] && [ "$status" -ne 44 ] && [ -t 0 ] && [ -z "${machine:-}" ]; then
    say_note "Your macOS login Keychain is locked. Unlocking it so Atlas can read its Vault key..."
    if security unlock-keychain "$HOME/Library/Keychains/login.keychain-db"; then
      held=$(keychain_vault_key)
      status=$?
    fi
  fi
  case $status in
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
  if [ -n "${keep_keychain_key:-}" ]; then
    say_note "Atlas couldn't read your login Keychain; keeping your existing Keychain Vault key as requested (--keep-keychain-key)."
    return 0
  fi
  fail 1 "Atlas couldn't read your login Keychain (it's locked, or access was denied), so it left your Vault's key as it was. Over SSH, unlock it first with: security unlock-keychain ~/Library/Keychains/login.keychain-db (or pass --keep-keychain-key on updates), or run this in Terminal on the Mac itself."
}

# A profile whose credentials/ holds sealed sign-ins, or whose database holds what the Vault
# seals (a saved login, the user's own model key, a subscription's token, a secret), lost the key
# they were sealed with: restored on a new computer without it, or moved to another folder, whose
# login Keychain item is another. A new key would open none of them. install.ps1 refuses the same.
refuse_a_key_sealed_files_wont_open_with() {
  holds_sealed || return 0
  words="$atlas_home holds sign-ins or Vault items sealed with a Vault key this computer doesn't have, so no new key was made. Put your old key back: add the line ATLAS_VAULT_KEY=<your old key> to $keys and run this again."
  [ "${os:-}" = macos ] &&
    words="$words On a Mac, your old key is in the login Keychain where this profile last ran, under $KEYCHAIN_SERVICE (Keychain Access shows it)."
  fail 1 "$words"
}

# Whether the profile holds sealed sign-ins in credentials/ or what the Vault seals in its
# database; stops where the database can't be read.
holds_sealed() {
  grep -qs '"sealed"' "$atlas_home"/credentials/*.json && return 0
  case $("$python" -I -c "$VAULT_SEALED_CHECK" "$atlas_home/atlas.db" </dev/null 2>>"$log") in
    no) return 1 ;;
    yes) return 0 ;;
    *) fail 1 "couldn't read $atlas_home/atlas.db to check what your Vault holds, so no new Vault key was made." ;;
  esac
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
  # App-driven runs (--machine) pin the app's own commit with --ref; keep the saved ref untouched so
  # a later manual installer run still follows the user's chosen branch (or main).
  kept_ref=$ref
  [ -n "$machine" ] && kept_ref=$saved_ref
  settings_tmp="$install_dir/settings.tmp.$$"
  {
    printf 'source=%s\nref=%s\nport=%s\nbrowser=%s\nlisten=%s\n' "$source" "$kept_ref" "$port" "$browser" "$listen"
    [ -z "$chrome_port" ] || printf 'chrome_port=%s\n' "$chrome_port"
  } >"$settings_tmp"
  commit_if_changed "$settings_tmp" "$install_dir/settings"
}
