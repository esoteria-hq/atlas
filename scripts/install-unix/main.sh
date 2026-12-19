# install.sh's flags, its install and uninstall from start to end, and what it says to do next.

DEFAULT_PORT=8700
# The Codex the app installs for the ChatGPT plan, into ~/.local/bin as Codex's own installer does
# (codex_program.KNOWN_GOOD, desktop/src/main/self-hosting/plan-installs.ts).
CODEX_VERSION=0.172.0

usage() {
  cat <<'EOF'
Installs Atlas's engine on this computer and keeps it running.

  install.sh [--from <git address or folder>] [--ref <branch, tag or commit>] [--port <n>]
             [--cloud-computer docker|smolvm] [--no-browser | --browser] [--listen <address> | --no-listen]
             [--keep-keychain-key] [--update] [--no-app] [--web | --no-web] [--machine]
  install.sh --prewarm --ref <40-hex-commit> [--from <git address or folder>]
  install.sh --uninstall [--remove-data] [--machine]

  --from            where to get Atlas's code (default: https://github.com/esoteria-hq/atlas)
  --ref             which version of it (default: that source's own)
  --port            the engine's port on 127.0.0.1 (default: 8700)
  --cloud-computer  docker or smolvm: also run Atlas's cloud computer on this computer
  --no-browser      don't give Atlas its own Chrome on this computer (remembered; --browser undoes it)
  --listen          let the Atlas app on your other computers reach this engine at <address>, this
                    computer's address on your network or Tailscale (such as 192.168.1.20), and
                    print the connect code they take (remembered; --no-listen undoes it)
  --keep-keychain-key  on a Mac over SSH whose login Keychain is locked during an update, keep
                       the existing Keychain Vault key without reading it now
  --update          two-phase update that keeps the engine running while fetching and warming caches
  --prewarm         fetch --ref and warm uv caches in the background without touching the running install
  --no-app          don't download the Atlas app (on a Mac or Linux)
  --web             also build the self-hosted web UI locally with Bun if no signed bundle is available
  --no-web          skip installing the self-hosted web UI bundle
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

run_cloud_computer() {
  if [ "$cloud_computer" = smolvm ]; then
    say_step cloud-computer "Starting Atlas's cloud computer in smolvm"
    if (cd "$atlas_home" && quietly env ATLAS_HOME="$atlas_home" "$atlas" cloud-computer smolvm); then
      say_note "Atlas's cloud computer runs in smolvm."
    else
      say_note "The smolvm cloud computer didn't start; install.log says why."
      cloud_failed=yes
    fi
    return 0
  fi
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
  if [ -n "$web_ready" ]; then
    if [ -n "$listen" ]; then
      case "$listen" in
        *:*) web_url="http://[$listen]:$port/" ;;
        *) web_url="http://$listen:$port/" ;;
      esac
      say_next "Or open Atlas in a browser at $web_url (sign in with the connect code below)."
    else
      say_next "Or open Atlas in a browser at http://127.0.0.1:$port/ (sign in with a code from atlas connect)."
    fi
  fi
  if [ -n "$app_elsewhere" ]; then
    say_next "Your profile was kept as it was, so the app doesn't connect to this engine yet. To connect it, run: ATLAS_HOME=$atlas_home $atlas setup --address http://127.0.0.1:$port (a token from before stops working)."
  fi
  if [ "$atlas_home" != "$HOME/.atlas" ]; then
    say_next "Your data is in $atlas_home, so start the app with ATLAS_HOME=$atlas_home for it to find this engine."
  fi
  if claude_code_found; then
    say_next "Choose a model: in Atlas, Settings › Language › Claude › Use (Claude Code is installed; run claude once to sign in if you haven't)."
  else
    say_next "Choose a model: install Claude Code (curl -fsSL https://claude.ai/install.sh | bash), run claude once to sign in, then in Atlas choose Settings › Language › Claude › Use."
  fi
  say_next "Or your ChatGPT plan: install Codex (curl -fsSL https://chatgpt.com/codex/install.sh | sh -s -- --release $CODEX_VERSION), run codex login, then Settings › Language › ChatGPT › Use."
  if [ "$supervisor" = systemd ] && [ ! -e "$system_root/var/lib/systemd/linger/$(id -un)" ]; then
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
  case "$listen" in
    *:*) reached="http://[$listen]:$port" ;;
    *) reached="http://$listen:$port" ;;
  esac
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

# A headless Linux server (SSH or --listen with no display) skips the GUI app.
headless_linux() {
  [ "$os" = linux ] && [ -z "${DISPLAY:-}" ] && [ -z "${WAYLAND_DISPLAY:-}" ] &&
    { [ -n "$listen" ] || [ -n "${SSH_CONNECTION:-}" ] || [ -n "${SSH_TTY:-}" ]; }
}

install() {
  check_programs git curl tar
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
  # The Linux app is taken only once openssl has checked its feed's signature.
  if [ "$os" = linux ] && [ -z "$no_app" ] && ! headless_linux && [ ! -x "$LINUX_APP_PLACE" ]; then
    check_programs openssl
  fi
  chrome_port=$saved_chrome_port
  code="$install_dir/code"
  client="$atlas_home/client.json"

  if [ "$update_mode" = yes ] && [ -d "$code/.git" ] &&
    in_code rev-parse --verify HEAD >/dev/null 2>&1 &&
    [ -x "$code/.venv/bin/atlas" ] && [ -x "$code/.venv/bin/python" ]; then
    update_install
  else
    get_uv
    get_code
    get_packages
    get_canvas_compiler
    get_browser_script_runtime
    get_web_bundle
    link_command
    write_settings
    set_up_profile
    make_vault_key
    keep_esoteria_apps
    [ -n "$cloud_computer" ] && run_cloud_computer
    [ "$supervisor" = systemd ] && leave_processes
    [ "$supervisor" = processes ] && leave_systemd_units
    if [ "$browser" = yes ]; then run_atlas_chrome; else stop_atlas_chrome; fi
    start_service
    wait_for_engine
  fi
  if [ -n "$listen" ]; then
    say_note "The engine answers on $listen:$port, and on this computer at 127.0.0.1:$port."
  else
    say_note "The engine answers on 127.0.0.1:$port."
  fi
  unfile_moved_vault_key
  if [ "$supervisor" = systemd ] && { [ -n "$listen" ] || headless_linux; } &&
    [ ! -e "$system_root/var/lib/systemd/linger/$(id -un)" ]; then
    if command -v loginctl >/dev/null 2>&1; then
      quietly loginctl enable-linger "$(id -un)" || true
    fi
    if [ ! -e "$system_root/var/lib/systemd/linger/$(id -un)" ]; then
      say_note "To keep Atlas running after you log out, run: sudo loginctl enable-linger $(id -un)"
    fi
  fi
  if [ "$os" = macos ]; then
    get_mac_app
  elif ! headless_linux; then
    get_linux_app
  fi
  [ "$update_mode" = yes ] || next_steps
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

update_install() {
  atlas="$code/.venv/bin/atlas"
  python="$code/.venv/bin/python"
  get_uv
  say_step code "Updating Atlas's code from $source"
  prev_head=$(in_code rev-parse HEAD)
  fetch_code
  if [ "$(cat "$install_dir/.prewarmed" 2>/dev/null || true)" != "$target_commit" ]; then
    warm_uv_cache "$prev_head" "$target_commit" || true
  fi
  if chrome_unchanged; then chrome_changed=no; else chrome_changed=yes; fi
  canvas_changed=yes
  if ! in_code cat-file -e "$target_commit:desktop/bun.lock" 2>/dev/null; then
    canvas_changed=no
  elif in_code diff --quiet "$prev_head" "$target_commit" -- desktop/bun.lock 2>/dev/null &&
    [ -f "$code/desktop/node_modules/typescript/package.json" ] &&
    [ -f "$code/desktop/node_modules/@types/react/package.json" ] &&
    [ -f "$code/desktop/node_modules/csstype/package.json" ]; then
    canvas_changed=no
  fi
  playwright_changed=yes
  if ! in_code cat-file -e "$target_commit:cloud_computer/run_code/package-lock.json" 2>/dev/null; then
    playwright_changed=no
  elif in_code diff --quiet "$prev_head" "$target_commit" -- cloud_computer/run_code/package-lock.json 2>/dev/null &&
    [ -f "$code/cloud_computer/run_code/node_modules/playwright-core/package.json" ]; then
    playwright_changed=no
  fi
  set_up_profile
  make_vault_key
  keep_esoteria_apps
  link_command
  write_settings
  [ "$supervisor" = systemd ] && leave_processes
  [ "$supervisor" = processes ] && leave_systemd_units

  stop_engine_service
  update_rollback_armed=yes
  checkout_code
  sync_packages_update
  [ -n "$cloud_computer" ] && run_cloud_computer
  [ "$canvas_changed" = yes ] && get_canvas_compiler
  [ "$playwright_changed" = yes ] && get_browser_script_runtime
  get_web_bundle
  if [ "$browser" = yes ]; then
    [ "$chrome_changed" = yes ] && run_atlas_chrome
  else
    stop_atlas_chrome
  fi
  start_service
  wait_for_engine
  update_rollback_armed=""
}

rollback_update() {
  [ -n "${prev_head:-}" ] || return 0
  quietly in_code checkout -q --force --detach "$prev_head" || true
  (cd "$code" && quietly uv_env sync --offline --locked --no-dev --extra claude \
    --no-binary-package claude-agent-sdk --color never) || true
  atlas="$code/.venv/bin/atlas"
  python="$code/.venv/bin/python"
  restart_engine_best_effort || true
}

cleanup_prewarm() {
  rm -rf "${prewarm_scratch:-}"
  rmdir "$install_dir/.prewarm" 2>/dev/null || true
  release_prewarm_lock
}

prewarm() {
  code="$install_dir/code"
  if [ ! -f "$install_dir/.atlas-install" ] || [ ! -d "$code/.git" ]; then
    exit 0
  fi
  check_programs git curl tar
  read_settings
  if [ -n "$from" ]; then
    source=$from
    case "$source" in *://* | *@*:*) ;; *) [ -d "$source" ] && source=$(absolute_dir "$source") ;; esac
  else
    source=${saved_source:-$DEFAULT_SOURCE}
  fi
  ref=$ref_flag
  browser=${browser_flag:-${saved_browser:-yes}}
  if [ -f "$install_dir/.prewarmed" ] && [ "$(cat "$install_dir/.prewarmed" 2>/dev/null)" = "$ref" ] &&
    in_code cat-file -e "$ref^{commit}" 2>/dev/null; then
    exit 0
  fi
  take_prewarm_lock || exit 0
  prewarm_scratch=""
  trap 'cleanup_prewarm' EXIT
  trap 'cleanup_prewarm; exit 143' INT TERM
  if [ -f "$install_dir/.prewarmed" ] && [ "$(cat "$install_dir/.prewarmed" 2>/dev/null)" = "$ref" ] &&
    in_code cat-file -e "$ref^{commit}" 2>/dev/null; then
    exit 0
  fi
  log="$install_dir/prewarm.log"
  : >"$log"
  get_uv
  if in_code remote get-url origin >/dev/null 2>&1; then
    quietly in_code remote set-url origin "$source" || exit 1
  else
    quietly in_code remote add origin "$source" || exit 1
  fi
  if ! in_code cat-file -e "$ref^{commit}" 2>/dev/null; then
    quietly in_code fetch --depth 1 origin "$ref" || exit 1
  fi
  current_head=$(in_code rev-parse --verify HEAD 2>/dev/null || true)
  if ! warm_uv_cache "$current_head" "$ref"; then
    exit 1
  fi
  printf '%s\n' "$ref" >"$install_dir/.prewarmed"
  release_prewarm_lock
  exit 0
}

uninstall() {
  log=$(mktemp "${TMPDIR:-/tmp}/atlas-uninstall.XXXXXX")
  say_step service "Stopping the engine and removing its service"
  if [ "$os" = macos ]; then
    quietly launchctl bootout "gui/$(id -u)/$MAC_LABEL"
    quietly launchctl bootout "user/$(id -u)/$MAC_LABEL"
    rm -f "$(mac_plist)"
    rm -rf "$(mac_logs)"
  else
    systemd_user_session >/dev/null 2>&1 || true
    if [ -f "$(linux_unit)" ]; then
      quietly systemctl --user disable --now "$LINUX_UNIT"
      rm -f "$(linux_unit)"
      quietly systemctl --user daemon-reload
    fi
    leave_processes
  fi
  remove_atlas_chrome
  if [ -d "$atlas_home/smolvm/state" ] && [ -x "$code/.venv/bin/atlas" ]; then
    say_step cloud-computer "Removing Atlas's cloud computer from smolvm"
    quietly env ATLAS_HOME="$atlas_home" "$code/.venv/bin/atlas" cloud-computer smolvm remove || true
  fi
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
  no_web=""
  web_build=""
  browser_flag=""
  listen_flag=""
  listen_given=""
  keep_keychain_key=""
  update_mode=""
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
      --web) web_build=yes; no_web=""; shift ;;
      --no-web) no_web=yes; web_build=""; shift ;;
      --no-browser) browser_flag=no; shift ;;
      --browser) browser_flag=yes; shift ;;
      --no-listen) listen_given=no; shift ;;
      --keep-keychain-key) keep_keychain_key=yes; shift ;;
      --update) update_mode=yes; shift ;;
      --prewarm) mode=prewarm; shift ;;
      --machine) machine=yes; shift ;;
      --uninstall) mode=uninstall; shift ;;
      --remove-data) remove_data=yes; shift ;;
      -h | --help) usage; exit 0 ;;
      *) printf 'Atlas install: %s is not a flag it knows.\n' "$1" >&2; usage >&2; exit 2 ;;
    esac
  done
  if [ "$mode" = prewarm ] && ! is_commit_sha "$ref_flag"; then
    printf 'Atlas install: --prewarm requires --ref with a 40-character commit SHA.\n' >&2
    exit 2
  fi
  case "$port_flag" in "" | [1-9] | [1-9][0-9] | [1-9][0-9][0-9] | [1-9][0-9][0-9][0-9] | [1-9][0-9][0-9][0-9][0-9]) ;;
    *) printf 'Atlas install: --port takes a number.\n' >&2; exit 2 ;;
  esac
  if [ -n "$port_flag" ] && [ "$port_flag" -gt 65535 ]; then
    printf 'Atlas install: --port takes a number between 1 and 65535.\n' >&2
    exit 2
  fi
  if [ "$listen_given" = yes ]; then
    valid_listen=no
    case "$listen_flag" in
      "" | [.-]*) ;;
      *:*:*)
        case "$listen_flag" in *[!0-9A-Fa-f:]*) ;; *) valid_listen=yes ;; esac
        ;;
      *[!A-Za-z0-9.-]*) ;;
      *) valid_listen=yes ;;
    esac
    if [ "$valid_listen" != yes ]; then
      printf "Atlas install: --listen takes this computer's address on your network or Tailscale, such as 192.168.1.20 or a host name, with no http:// or port.\n" >&2
      exit 2
    fi
  fi
  case "$cloud_computer" in "" | docker | smolvm) ;;
    *) printf 'Atlas install: --cloud-computer takes docker or smolvm.\n' >&2; exit 2 ;;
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
  web_ready=""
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
  if [ "$mode" = uninstall ]; then
    uninstall
  elif [ "$mode" = prewarm ]; then
    prewarm
  else
    install
  fi
}
