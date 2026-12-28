# Where Linux has no systemd user session (a container, WSL without systemd): the engine and
# Atlas's Chrome as processes the installer starts, and atlas-service, which starts them again.

sh_quote() { printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"; }

autostart_entry() { echo "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/$MAC_LABEL.desktop"; }

# Without systemd, each service is a script in services/ that runs its command again two seconds
# after it stops, as the unit's Restart=always does.
write_engine_process() {
  mkdir -p "$install_dir/services"
  cat >"$install_dir/services/engine" <<EOF
#!/bin/sh
# Atlas's engine for this user, written by scripts/install.sh where there is no systemd user
# session: $LINUX_UNIT's \`atlas serve\` on $(engine_host), run again whenever it stops, but
# for an engine without its Vault key (exit 78), as the unit does.
set -a && . $(sh_quote "$atlas_home/keys.env") && set +a
export ATLAS_HOME=$(sh_quote "$atlas_home") PATH=$(sh_quote "$(service_path)")
cd $(sh_quote "$atlas_home") || exit 1
umask 077
while :; do $(sh_quote "$atlas") serve --host $(engine_host) --port $port; [ \$? = 78 ] && exit 78; sleep 2; done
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
  until settled "$!" "$1"; do sleep 0.1; done
}

# Whether process $1 has become service $2 for good, or has ended. Until then stop would leave it
# running: it has no group of its own to signal yet, or its command line is blank, as Linux shows
# it while one program replaces another.
settled() {
  [ "$(tr '\0' ' ' 2>/dev/null <"/proc/$1/cmdline")" = "/bin/sh $here/services/$2 " ] && return 0
  read -r line 2>/dev/null <"/proc/$1/stat" || return 0
  set -- ${line##*")"}
  [ "$1" = Z ]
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
