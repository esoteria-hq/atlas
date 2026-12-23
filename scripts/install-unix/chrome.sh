# Atlas's own Chrome on this computer: which Chrome it runs, fetched when none is installed, its
# port and its service.

CHROME_LABEL=ai.esoteria.atlas.chrome
CHROME_UNIT="atlas-chrome.service"
CHROME_PORT=8791
CHROME_VERSION=158.0.8127.88
chrome_unit_changed=""
running_chrome=""

# Atlas's Chrome
# (docs/adr/2026-11-30-a-self-hosted-atlas-browses-in-its-own-chrome-on-the-users-computer.md):
# the cloud computer's own service run on this computer, browser only, headless on a profile of
# its own in $atlas_home/atlas-chrome, on 127.0.0.1:$chrome_port (choose_chrome_port) behind the
# key `atlas chrome set-up` makes. It starts before the engine, which reads its config line at
# start. A failure leaves the engine to run without it (exit 10).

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

sandbox_stopped_it() { case "$chrome_said" in *sandbox*) return 0 ;; esac; return 1; }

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
    if [ "$place" != "${running_chrome:-}" ]; then
      chrome_starts "$place" || continue
    fi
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
  running_chrome=""
  if [ "$os" != macos ] && [ -n "${chrome_port:-}" ]; then
    serving=$(service_chrome)
    if [ -n "$serving" ] && [ -x "$serving" ] && [ "$(chrome_at "$chrome_port")" = ours ]; then
      running_chrome=$serving
    fi
  fi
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
  [ "$chrome" = "${running_chrome:-}" ] && return 0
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
  plist=$(chrome_plist)
  mkdir -p "$(dirname "$plist")" "$logs"
  write_log_writer
  # ProcessType Interactive keeps launchd from throttling Atlas's Chrome under CPU or swap pressure.
  plist_tmp="${plist}.tmp.$$"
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
  <key>ProcessType</key><string>Interactive</string>
  <key>ExitTimeOut</key><integer>$MAC_EXIT_TIMEOUT</integer>
  <key>Umask</key><integer>63</integer>
  <key>StandardOutPath</key><string>$(xml "$logs/chrome.log")</string>
  <key>StandardErrorPath</key><string>$(xml "$logs/chrome.log")</string>
</dict>
</plist>
EOF
  } >"$plist_tmp"
  commit_if_changed "$plist_tmp" "$plist"
}

# The display variables go in only when this login has them, so Take over can show a window.
write_chrome_linux_unit() {
  unit=$(chrome_unit)
  mkdir -p "$(dirname "$unit")"
  unit_tmp="${unit}.tmp.$$"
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
    for name in DISPLAY WAYLAND_DISPLAY; do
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
  } >"$unit_tmp"
  commit_if_changed "$unit_tmp" "$unit"
  chrome_unit_changed=$file_changed
}

start_chrome_service() {
  if [ "$os" = macos ]; then
    write_chrome_mac_service
    stop_mac_service "$CHROME_LABEL" || return 1
    bootstrap_mac_service "$CHROME_LABEL" "$(chrome_plist)"
  elif [ "$supervisor" = processes ]; then
    write_chrome_process
    write_atlas_service
    quietly "$install_dir/atlas-service" stop chrome
    quietly "$install_dir/atlas-service" start chrome
  else
    write_chrome_linux_unit
    if [ "$chrome_unit_changed" = yes ]; then
      quietly systemctl --user daemon-reload &&
        quietly systemctl --user enable "$CHROME_UNIT" || return 1
    fi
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
  wait_step=${ATLAS_INSTALL_WAIT_STEP:-0.15}
  case "$wait_step" in
    1) max_tries=30 ;;
    *) max_tries=200 ;;
  esac
  tries=0
  while [ "$tries" -lt "$max_tries" ]; do
    [ "$(chrome_at "$chrome_port")" = ours ] && return 0
    tries=$((tries + 1))
    sleep "$wait_step"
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

chrome_service_exists() {
  if [ "$os" = macos ]; then
    [ -f "$(chrome_plist)" ]
  elif [ "$supervisor" = processes ]; then
    [ -f "$install_dir/services/chrome" ]
  else
    [ -f "$(chrome_unit)" ]
  fi
}

chrome_unchanged() {
  [ "$browser" = yes ] || return 1
  [ -n "${prev_head:-}" ] || return 1
  [ -n "${chrome_port:-}" ] && [ "$chrome_port" != "$port" ] || return 1
  in_code diff --quiet "$prev_head" "$target_commit" -- cloud_computer/ scripts/install-unix/chrome.sh 2>/dev/null || return 1
  chrome_service_exists || return 1
  if [ "$os" = macos ]; then
    grep -q '<key>ProcessType</key><string>Interactive</string>' "$(chrome_plist)" 2>/dev/null || return 1
  fi
  serving=$(service_chrome)
  [ -n "$serving" ] && [ -x "$serving" ] || return 1
  [ "$(chrome_at "$chrome_port")" = ours ] || return 1
  grep -Eq "^atlas_chrome:[[:space:]]*['\"]?http://127\.0\.0\.1:${chrome_port}['\"]?[[:space:]]*$" \
    "$atlas_home/config.yaml" 2>/dev/null
}

sync_chrome_packages() {
  if [ "${update_mode:-}" = yes ]; then
    (cd "$code/cloud_computer" && quietly uv_env sync --offline --locked --no-dev) && return 0
  fi
  (cd "$code/cloud_computer" && quietly uv_env sync --locked --no-dev)
}

run_atlas_chrome() {
  say_step chrome "Setting up Atlas's own Chrome on this computer"
  choose_chrome_port
  write_settings
  if sync_chrome_packages &&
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
    quietly launchctl bootout "user/$(id -u)/$CHROME_LABEL"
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
