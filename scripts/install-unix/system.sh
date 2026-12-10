# Whether install.sh can install on this computer, what keeps Atlas running here (launchd,
# a systemd user session, or neither), and its lock: one install at a time.

pid_alive() {
  kill -0 "$1" 2>/dev/null || return 1
  if [ -r "/proc/$1/stat" ]; then
    read -r stat_line <"/proc/$1/stat" 2>/dev/null || return 0
    case "${stat_line##*") "}" in
      Z*) return 1 ;;
    esac
  fi
  return 0
}

write_lock_pid() {
  printf '%s\n' "$$" >"$1/pid.$$" && mv -f "$1/pid.$$" "$1/pid"
}

read_lock_pid() {
  rlp_pid=$(cat "$1/pid" 2>/dev/null || true)
  if [ -z "$rlp_pid" ]; then
    sleep 0.1
    rlp_pid=$(cat "$1/pid" 2>/dev/null || true)
  fi
  printf '%s' "$rlp_pid"
}

install_lock_held() {
  [ -d "$install_dir/.lock" ] || return 1
  ilh_pid=$(read_lock_pid "$install_dir/.lock")
  [ -z "$ilh_pid" ] || pid_alive "$ilh_pid"
}

prewarm_lock_dir=""
take_prewarm_lock() {
  if install_lock_held; then
    return 1
  fi
  prewarm_lock_dir="$install_dir/.prewarm.lock"
  if ! mkdir "$prewarm_lock_dir" 2>/dev/null; then
    other=$(read_lock_pid "$prewarm_lock_dir")
    if [ -n "$other" ] && pid_alive "$other"; then
      prewarm_lock_dir=""
      return 1
    fi
    rm -rf "$prewarm_lock_dir"
    mkdir "$prewarm_lock_dir" || { prewarm_lock_dir=""; return 1; }
  fi
  write_lock_pid "$prewarm_lock_dir"
  if install_lock_held; then
    release_prewarm_lock
    return 1
  fi
  return 0
}
release_prewarm_lock() {
  if [ -n "$prewarm_lock_dir" ]; then rm -rf "$prewarm_lock_dir"; prewarm_lock_dir=""; fi
}

signal_prewarm_tree() {
  sp_sig=$1
  sp_pid=$2
  sp_pgid=$(ps -o pgid= -p "$sp_pid" 2>/dev/null | tr -d '[:space:]')
  sp_self_pgid=$(ps -o pgid= -p "$$" 2>/dev/null | tr -d '[:space:]')
  if [ -n "$sp_pgid" ] && [ "$sp_pgid" = "$sp_pid" ] && [ "$sp_pgid" != "$sp_self_pgid" ]; then
    kill "-$sp_sig" -- "-$sp_pgid" 2>/dev/null || true
  else
    sp_children=$(ps -eo pid=,ppid= 2>/dev/null | awk -v p="$sp_pid" '$2 == p { print $1 }')
    for sp_child in $sp_children; do
      kill "-$sp_sig" "$sp_child" 2>/dev/null || true
    done
    kill "-$sp_sig" "$sp_pid" 2>/dev/null || true
  fi
}

# Ends any background --prewarm after a real install or update holds .lock, so prewarm never
# blocks or races with one.
stop_prewarm() {
  pw_lock="$install_dir/.prewarm.lock"
  if [ -d "$pw_lock" ]; then
    pw_pid=$(read_lock_pid "$pw_lock")
    if [ -n "$pw_pid" ] && [ "$pw_pid" != "$$" ] && pid_alive "$pw_pid"; then
      signal_prewarm_tree TERM "$pw_pid"
      pw_tries=0
      while pid_alive "$pw_pid" && [ "$pw_tries" -lt 20 ]; do
        sleep 0.1
        pw_tries=$((pw_tries + 1))
      done
      if pid_alive "$pw_pid"; then
        signal_prewarm_tree KILL "$pw_pid"
      fi
    fi
    rm -f "$install_dir/code/.git/index.lock" "$install_dir/code/.git/"*.lock 2>/dev/null || true
    rm -rf "$pw_lock"
  fi
  rm -rf "$install_dir/.prewarm"
}

lock_dir=""
take_lock() {
  lock_dir="$install_dir/.lock"
  if ! mkdir "$lock_dir" 2>/dev/null; then
    other=$(read_lock_pid "$lock_dir")
    if [ -n "$other" ] && pid_alive "$other"; then
      lock_dir=""
      fail 5 "another Atlas install is running (process $other); try again when it ends."
    fi
    rm -rf "$lock_dir"
    mkdir "$lock_dir" || { lock_dir=""; fail 1 "couldn't lock $install_dir."; }
  fi
  write_lock_pid "$lock_dir"
  stop_prewarm
}
release_lock() {
  if [ -n "$lock_dir" ]; then rm -rf "$lock_dir"; lock_dir=""; fi
}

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

# Whether this login has a systemd user session to keep Atlas running: its manager answers. A
# container, WSL without systemd and a distribution with another init have none, so Atlas runs as
# processes the installer starts (atlas-service). su and sudo -u leave XDG_RUNTIME_DIR unset though
# the user's manager may run, as Hermes Agent found.
systemd_user_session() {
  command -v systemctl >/dev/null 2>&1 || return 1
  if [ -z "${XDG_RUNTIME_DIR:-}" ] && [ -O "$system_root/run/user/$(id -u)" ]; then
    export XDG_RUNTIME_DIR="$system_root/run/user/$(id -u)"
  fi
  case "$(systemctl --user is-system-running </dev/null 2>/dev/null)" in
    running | degraded | starting | initializing) return 0 ;;
  esac
  return 1
}

# Docker's and Podman's mark inside a container.
in_container() { [ -f "$system_root/.dockerenv" ] || [ -f "$system_root/run/.containerenv" ]; }
