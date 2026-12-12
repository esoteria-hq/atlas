# The Atlas app on this computer: a Mac's from Esoteria's download, Linux's AppImage from its
# feed, kept only when Esoteria's release key signed it.

MAC_APP_URL=https://downloads.esoteria.ai/atlas/stable/darwin/universal/Atlas-latest.dmg
# Each Linux chip's feed folder, beside its newest AppImage (scripts/publish_desktop.py).
LINUX_APP_FEEDS=https://downloads.esoteria.ai/atlas/stable/linux
LINUX_APP_PLACE="$HOME/Applications/Atlas.AppImage"
# The keys a Linux feed must be signed by: desktop/build/linux-update-keys.pem as it is, copied here
# because the installer runs on its own (tests/scripts/test_install_linux_app.py holds them equal).
LINUX_UPDATE_KEYS='# The Ed25519 public keys a Linux update feed must be signed by, one PEM block each
# (docs/adr/2026-12-04-linux-updates-are-signed-by-esoterias-release-key.md). The app is built
# with them, scripts/publish_desktop.py checks each signature against them before it publishes,
# and the installer carries a copy of this whole file (scripts/install-unix/app.sh).
#
# The release key of Esoteria, added 2026-12-06. Its private half is the secret
# LINUX_UPDATE_SIGNING_KEY of the desktop-release environment.
-----BEGIN PUBLIC KEY-----
MCowBQYDK2VwAyEAcU5F/Czzjf3VhR5EK/E/UGXYbvGXJ+5mVPN6k5J8im8=
-----END PUBLIC KEY-----
#
# The nightly release key of Esoteria, added 2026-12-12. Its private half is the secret
# LINUX_UPDATE_SIGNING_KEY of the desktop-nightly-release environment.
-----BEGIN PUBLIC KEY-----
MCowBQYDK2VwAyEApMBlC/Dk+GBzK5d1FZUdealwN2JnFbKrPHv686Xh7/s=
-----END PUBLIC KEY-----
'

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
  if quietly download -fL --retry 3 -o "$scratch/Atlas.dmg" "$MAC_APP_URL" &&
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
  if quietly download -fL --retry 3 -o "$scratch/feed.yml" "$LINUX_APP_FEEDS/$chip/$feed"; then
    # A release from before Linux feeds were signed has no signature beside its feed: Atlas is
    # installed and the app waits for a signed release.
    if ! quietly download -fL --retry 3 -o "$scratch/feed.yml.sig" "$LINUX_APP_FEEDS/$chip/$feed.sig"; then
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
      quietly download -fL --retry 3 -o "$scratch/Atlas.AppImage" "$LINUX_APP_FEEDS/$chip/$name"; then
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
  printf '%s\n' '[Desktop Entry]' 'Type=Application' 'Name=Atlas' 'Comment=Your AI agent' \
    "Exec=\"$1\" %U" 'Icon=ai.esoteria.atlas' 'StartupWMClass=ai.esoteria.atlas' \
    'Categories=Office;' 'Terminal=false' >"$shared/applications/ai.esoteria.atlas.desktop"
}
