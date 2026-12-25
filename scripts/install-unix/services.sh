# The engine's service, which keeps it running: a LaunchAgent on a Mac, a systemd user unit on
# Linux, each through the log writer, and waiting for the engine to answer.

MAC_LABEL=ai.esoteria.atlas.engine
MAC_EXIT_TIMEOUT=120
LINUX_UNIT=atlas.service
linux_unit_changed=""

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
  write_if_changed "$install_dir/log-writer" <<'EOF'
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
  # the engine's own process. With no Vault key it stops, saying why in its log and in the
  # profile's engine-cant-start.txt, which the app shows (the engine's own refusal writes the
  # same, atlas/vault_key_needed.py), and launchd starts it again at most every 10 s. The log
  # writer becomes it too; launchd's own output path is the same log, for a shell or writer that
  # can't start to say why there.
  launcher='if [ -f "$0" ]; then set -a && . "$0" && set +a; fi; if [ -z "${ATLAS_VAULT_KEY:-}" ]; then'
  launcher="$launcher ATLAS_VAULT_KEY=\$(security find-generic-password -s $KEYCHAIN_SERVICE"
  launcher="$launcher -a $(keychain_account) -w) || { said=\"The Vault key is missing. There's"
  launcher="$launcher none in \$0 or the login Keychain ($KEYCHAIN_SERVICE). Unlock the login"
  launcher="$launcher Keychain, or add the line ATLAS_VAULT_KEY=<the profile's key> to \$0. Atlas"
  launcher="$launcher then starts again by itself within 10 seconds.\"; echo \"\$said\" >&2;"
  launcher="$launcher echo \"\$said\" >\"\$ATLAS_HOME/engine-cant-start.txt\"; exit 78; };"
  launcher="$launcher export ATLAS_VAULT_KEY; fi; exec \"\$@\""
  # ProcessType Interactive keeps launchd from throttling the local engine under CPU or swap pressure.
  write_if_changed "$plist" <<EOF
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
  <key>ProcessType</key><string>Interactive</string>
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
  write_if_changed "$unit" <<EOF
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
# An engine without the Vault key its profile's sealed sign-ins need stops with 78 and says why
# (atlas/vault_key_needed.py): started again every 2 s it would only say it again.
RestartPreventExitStatus=78
KillMode=mixed
TimeoutStopSec=120
WatchdogSec=5min
NotifyAccess=main
UMask=0077

[Install]
WantedBy=default.target
EOF
  linux_unit_changed=$file_changed
}

mac_job_loaded() { launchctl print "$1" >/dev/null 2>&1; }

# bootout returns while the engine is still stopping, and until launchd has dropped the job it
# refuses to bootstrap the label again; it kills the engine once ExitTimeOut has passed.
stop_mac_service() {
  label=${1:-$MAC_LABEL}
  for domain in "gui/$(id -u)" "user/$(id -u)"; do
    target="$domain/$label"
    mac_job_loaded "$target" || continue
    quietly launchctl bootout "$target"
    deadline=$((SECONDS + MAC_EXIT_TIMEOUT + 10))
    while mac_job_loaded "$target"; do
      [ "$SECONDS" -lt "$deadline" ] || return 1
      sleep 0.05
    done
  done
}

stop_engine_service() {
  if [ "$os" = macos ]; then
    stop_mac_service ||
      fail 8 "the engine from before didn't stop within $((MAC_EXIT_TIMEOUT + 10)) seconds, so the new one couldn't start."
  elif [ "$supervisor" = processes ]; then
    [ -x "$install_dir/atlas-service" ] && quietly "$install_dir/atlas-service" stop engine
  else
    [ -f "$(linux_unit)" ] && quietly systemctl --user stop "$LINUX_UNIT" || true
  fi
}

# Tries gui/<uid> first; on a headless Mac over SSH with no GUI login session, falls back to
# user/<uid>.
bootstrap_mac_service() {
  label=$1
  plist=$2
  domain="gui/$(id -u)"
  quietly launchctl enable "$domain/$label"
  if quietly launchctl bootstrap "$domain" "$plist"; then
    return 0
  fi
  domain="user/$(id -u)"
  quietly launchctl enable "$domain/$label"
  quietly launchctl bootstrap "$domain" "$plist"
}

start_service() {
  say_step service "Starting the engine and keeping it running"
  if [ "$os" = macos ]; then
    write_mac_service
    stop_mac_service ||
      fail 8 "the engine from before didn't stop within $((MAC_EXIT_TIMEOUT + 10)) seconds, so the new one couldn't start."
    bootstrap_mac_service "$MAC_LABEL" "$(mac_plist)" ||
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
    if [ "$linux_unit_changed" = yes ]; then
      if ! { quietly systemctl --user daemon-reload &&
        quietly systemctl --user enable "$LINUX_UNIT"; }; then
        fail 8 "systemd wouldn't start the engine ($(linux_unit))."
      fi
    fi
    quietly systemctl --user restart "$LINUX_UNIT" ||
      fail 8 "systemd wouldn't start the engine ($(linux_unit))."
  fi
}

restart_engine_best_effort() {
  if [ "$os" = macos ]; then
    write_mac_service || true
    stop_mac_service || true
    bootstrap_mac_service "$MAC_LABEL" "$(mac_plist)" || true
  elif [ "$supervisor" = processes ]; then
    write_engine_process || true
    write_atlas_service || true
    quietly "$install_dir/atlas-service" stop engine || true
    quietly "$install_dir/atlas-service" start engine || true
  else
    write_linux_unit || true
    if [ "$linux_unit_changed" = yes ]; then
      quietly systemctl --user daemon-reload || true
      quietly systemctl --user enable "$LINUX_UNIT" || true
    fi
    quietly systemctl --user restart "$LINUX_UNIT" || true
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

wait_for_engine() {
  token=""
  [ -n "$engine_client" ] && token=$(client_field token "$engine_client")
  wait_step=${ATLAS_INSTALL_WAIT_STEP:-0.15}
  case "$wait_step" in
    1) max_tries=120 ;;
    *) max_tries=800 ;;
  esac
  tries=0
  while [ "$tries" -lt "$max_tries" ]; do
    if [ -n "$token" ]; then
      status=$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $token" "http://127.0.0.1:$port/health" 2>/dev/null)
      [ "$status" = 200 ] && return 0
      if [ "$status" = 401 ] && [ ! -e "$atlas_home/token.sha256" ]; then
        say_note "The app on this computer is signed out of this Atlas. To sign it back in, run: ATLAS_HOME=$atlas_home $atlas setup --address http://127.0.0.1:$port"
        return 0
      fi
    else
      status=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$port/health" 2>/dev/null)
      case "$status" in "" | 000) ;; *) return 0 ;; esac
    fi
    tries=$((tries + 1))
    sleep "$wait_step"
  done
  engine_log_tail
  fail 8 "the engine started but didn't answer on 127.0.0.1:$port within two minutes."
}
