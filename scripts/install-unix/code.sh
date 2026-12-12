# Atlas's code and what it runs on: uv, the code from its source, Python and its packages, each
# in Atlas's own folder, and the `atlas` command a terminal runs.

UV_VERSION=0.11.2
DEFAULT_SOURCE=https://github.com/esoteria-hq/atlas

uv_sha256() {
  case "$1" in
    aarch64-apple-darwin) echo 4beaa9550f93ef7f0fc02f7c28c9c48cd61fe30db00f5ac8947e0a425c3fb282 ;;
    x86_64-apple-darwin) echo a9c3653245031304c50dd60ac0301bf6c112e12c38c32302a71d4fa6a63ba2cb ;;
    x86_64-unknown-linux-gnu) echo 7ac2ca0449c8d68dae9b99e635cd3bc9b22a4cb1de64b7c43716398447d42981 ;;
    aarch64-unknown-linux-gnu) echo 04792cac761c4a6ba78267f36f2af541b7f92196d42ac55d21d3ff6b0f5ab6a5 ;;
  esac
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

# Whether git addresses $1 and $2 name one repository, as GitHub takes an address with .git or a
# trailing / for the same one.
same_repository() { [ "$(repository_of "$1")" = "$(repository_of "$2")" ]; }
repository_of() { set -- "${1%/}"; printf '%s' "${1%.git}"; }

fetch_code() {
  code_ref=$ref
  [ -z "$code_ref" ] && same_repository "$source" "$DEFAULT_SOURCE" && code_ref=${pasted_commit:-}
  mkdir -p "$code"
  [ -d "$code/.git" ] || quietly git init -q "$code" || fail 6 "couldn't make $code."
  if in_code remote get-url origin >/dev/null 2>&1; then
    quietly in_code remote set-url origin "$source"
  else
    quietly in_code remote add origin "$source"
  fi
  if is_commit_sha "$code_ref" && in_code cat-file -e "$code_ref^{commit}" 2>/dev/null; then
    target_commit=$code_ref
    return 0
  fi
  quietly in_code fetch --depth 1 origin "${code_ref:-HEAD}" ||
    fail 6 "couldn't fetch Atlas's code from $source${code_ref:+ at $code_ref}. Check the address, and that you can reach it."
  target_commit=$(in_code rev-parse FETCH_HEAD) ||
    fail 6 "couldn't resolve fetched code in $code."
}

checkout_code() {
  quietly in_code checkout -q --force --detach "$target_commit" ||
    fail 6 "couldn't check out the fetched code in $code."
  say_note "Atlas $(in_code rev-parse --short HEAD)"
}

get_code() {
  if [ -d "$code/.git" ]; then say_step code "Updating Atlas's code from $source"; else say_step code "Getting Atlas's code from $source"; fi
  fetch_code
  checkout_code
}

# shellcheck disable=SC2317 # reached through quietly
uv_env() {
  env -u VIRTUAL_ENV -u UV_PROJECT_ENVIRONMENT \
    UV_CACHE_DIR="$install_dir/cache" UV_PYTHON_INSTALL_DIR="$install_dir/python" \
    UV_PYTHON_PREFERENCE=only-managed UV_PYTHON_INSTALL_BIN=0 UV_NO_CONFIG=1 UV_NO_PROGRESS=1 \
    "$uv" "$@"
}

warm_uv_project() {
  warm_from=$1
  warm_to=$2
  warm_subdir=$3
  shift 3
  if [ -n "$warm_subdir" ]; then warm_prefix="$warm_subdir/"; else warm_prefix=""; fi
  if [ -n "$warm_from" ] &&
    in_code diff --quiet "$warm_from" "$warm_to" -- \
      "${warm_prefix}pyproject.toml" "${warm_prefix}uv.lock" "${warm_prefix}.python-version" 2>/dev/null; then
    return 0
  fi
  if ! in_code cat-file -e "$warm_to:${warm_prefix}pyproject.toml" 2>/dev/null &&
    ! in_code cat-file -e "$warm_to:${warm_prefix}uv.lock" 2>/dev/null; then
    return 0
  fi
  warm_dir="$prewarm_scratch/${warm_subdir:-engine}"
  mkdir -p "$warm_dir" || return 1
  for wf in pyproject.toml uv.lock .python-version; do
    if in_code cat-file -e "$warm_to:${warm_prefix}$wf" 2>/dev/null; then
      in_code show "$warm_to:${warm_prefix}$wf" >"$warm_dir/$wf" || return 1
    fi
  done
  (
    cd "$warm_dir" &&
      env -u VIRTUAL_ENV \
        UV_PROJECT_ENVIRONMENT="$warm_dir/venv" \
        UV_CACHE_DIR="$install_dir/cache" UV_PYTHON_INSTALL_DIR="$install_dir/python" \
        UV_PYTHON_PREFERENCE=only-managed UV_PYTHON_INSTALL_BIN=0 UV_NO_CONFIG=1 UV_NO_PROGRESS=1 \
        "$uv" sync "$@" --no-install-project --color never </dev/null >>"$log" 2>&1
  )
}

warm_uv_cache() {
  warm_base=$1
  warm_target=$2
  prewarm_scratch="$install_dir/.prewarm/$$"
  warm_ok=yes
  warm_uv_project "$warm_base" "$warm_target" "" \
    --locked --no-dev --extra claude --no-binary-package claude-agent-sdk || warm_ok=no
  if [ "$warm_ok" = yes ] && [ "$browser" = yes ]; then
    warm_uv_project "$warm_base" "$warm_target" "cloud_computer" --locked --no-dev || warm_ok=no
  fi
  rm -rf "$prewarm_scratch"
  rmdir "$install_dir/.prewarm" 2>/dev/null || true
  prewarm_scratch=""
  [ "$warm_ok" = yes ]
}

# uv says "Downloading numpy (5.2MiB)" as a download starts and " Downloaded numpy" once it has it.
log_and_count_downloads() {
  sizes=""
  got=0
  while IFS= read -r line || [ -n "$line" ]; do
    printf '%s\n' "$line" >>"$log"
    case "$line" in
      "Downloading "*" ("[0-9]*[KMG]"iB)")
        name=${line#Downloading }
        name=${name% (*}
        amount=${line##* (}
        amount=${amount%iB)}
        number=${amount%?}
        case "$amount" in *K) per=1 ;; *M) per=1024 ;; *) per=1048576 ;; esac
        case "$number" in *.*) tenths=${number%%.*}${number#*.} ;; *) tenths=${number}0 ;; esac
        sizes="$sizes$((10#$tenths * per / 10))	$name"$'\n'
        ;;
      " Downloaded "*)
        while IFS='	' read -r kib known; do
          [ "$known" = "${line# Downloaded }" ] || continue
          got=$((got + kib))
          [ -z "$machine" ] || printf 'progress\t%s\t%s\n' "$1" $((got * 1024 / 1000000))
          break
        done <<EOF
$sizes
EOF
        ;;
    esac
  done
}

get_packages() {
  say_step packages "Installing Python and Atlas's packages (the first time takes a few minutes)"
  (cd "$code" && uv_env sync --locked --no-dev --extra claude --no-binary-package claude-agent-sdk \
    --color never </dev/null 2>&1) | log_and_count_downloads packages ||
    fail 7 "couldn't install Atlas's packages."
  atlas="$code/.venv/bin/atlas"
  python="$code/.venv/bin/python"
  [ -x "$atlas" ] || fail 7 "the packages installed, but $atlas isn't there."
}

sync_packages_update() {
  say_step packages "Installing Python and Atlas's packages (the first time takes a few minutes)"
  if ! { (cd "$code" && uv_env sync --offline --locked --no-dev --extra claude --no-binary-package claude-agent-sdk \
    --color never </dev/null 2>&1) | log_and_count_downloads packages; }; then
    (cd "$code" && uv_env sync --locked --no-dev --extra claude --no-binary-package claude-agent-sdk \
      --color never </dev/null 2>&1) | log_and_count_downloads packages ||
      fail 7 "couldn't install Atlas's packages."
  fi
  atlas="$code/.venv/bin/atlas"
  python="$code/.venv/bin/python"
  [ -x "$atlas" ] || fail 7 "the packages installed, but $atlas isn't there."
}

# The TypeScript and React types the Canvas compiler checks a Canvas with
# (docs/adr/2026-10-31-canvases-compile-on-the-server.md), from npm's registry at the version and
# integrity the desktop's lockfile pins, in the code's desktop/node_modules, where
# desktop/canvas/compile.mjs finds them. Atlas runs without them; it makes no Canvas.
get_canvas_compiler() {
  for package in typescript @types/react csstype; do
    pinned=$(sed -n "s|^    \"$package\": \[\"$package@\([^\"]*\)\", .*\"\(sha512-[^\"]*\)\"\],\$|\1 \2|p" "$code/desktop/bun.lock" 2>/dev/null)
    get_npm_package "$package" "$pinned" "$code/desktop/node_modules" && continue
    say_note "Atlas couldn't download $package, which it makes Canvases with, so it can't make one yet. Run this again to try once more."
    return 0
  done
}

# The playwright-core Atlas's browser scripts run with
# (docs/adr/2026-11-02-browser-scripts-run-through-an-allow-list.md), at the version and integrity
# run_code's lockfile pins, where the Chrome service's worker finds it. Atlas browses without it;
# it runs no script.
get_browser_script_runtime() {
  pinned=$("$python" -I -c 'import json, sys
held = json.load(open(sys.argv[1]))["packages"]["node_modules/playwright-core"]
print(held["version"], held["integrity"])' "$code/cloud_computer/run_code/package-lock.json" 2>/dev/null)
  get_npm_package playwright-core "$pinned" "$code/cloud_computer/run_code/node_modules" && return 0
  say_note "Atlas couldn't download playwright-core, which it runs browser scripts with, so it can't run one yet. Run this again to try once more."
}

# The self-hosted Web UI (desktop/web/dist) and Canvas runtime (desktop/out/canvas/runtime.js),
# installed from a local bundle, a pre-built --from checkout, Esoteria's signed web feed, or
# (with --web / ATLAS_WEB_BUILD=1) a local Bun build. Never blocks installing the engine unless a
# downloaded feed fails signature or digest verification.
get_web_bundle() {
  [ "$no_web" = yes ] && return 0
  helper="$code/scripts/install_web_bundle.py"
  [ -f "$helper" ] || return 0
  set -- --code "$code" --bun-dir "$install_dir/bun"
  [ -d "$source" ] && set -- "$@" --from-source "$source"
  [ "$web_build" = yes ] && set -- "$@" --build
  status=0
  quietly "$python" "$helper" "$@" || status=$?
  if [ "$status" -eq 0 ]; then
    web_ready=yes
  elif [ "$status" -eq 2 ]; then
    fail 1 "the Atlas web bundle failed signature or digest verification, so it wasn't installed."
  fi
}

# The npm package $1 at $2, its pinned "version sha512-integrity", in the node_modules folder $3.
get_npm_package() {
  pinned=$2
  [ -n "$pinned" ] || return 1
  version=${pinned% *}
  folder="$3/$1"
  [ "$(version_of "$folder")" = "$version" ] && return 0
  scratch=$(mktemp -d "${TMPDIR:-/tmp}/atlas-npm.XXXXXX") || return 1
  url="https://registry.npmjs.org/$1/-/${1##*/}-$version.tgz"
  if quietly download -fsSL --retry 3 -o "$scratch/package.tgz" "$url" &&
    [ "$(integrity_of "$scratch/package.tgz")" = "${pinned#* }" ] &&
    mkdir "$scratch/package" && quietly tar -xzf "$scratch/package.tgz" -C "$scratch/package" --strip-components 1 &&
    mkdir -p "$(dirname "$folder")" && rm -rf "$folder" && mv "$scratch/package" "$folder"; then
    rm -rf "$scratch"
    return 0
  fi
  rm -rf "$scratch"
  return 1
}

version_of() { "$python" -I -c 'import json, sys; print(json.load(open(sys.argv[1]))["version"])' "$1/package.json" 2>/dev/null; }

integrity_of() {
  "$python" -I -c 'import base64, hashlib, sys
print("sha512-" + base64.b64encode(hashlib.sha512(open(sys.argv[1], "rb").read()).digest()).decode())' "$1"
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
  if [ "$os" = linux ] && [ "${SHELL:-}" != "${SHELL%/bash}" ] && [ -f "$HOME/.bashrc" ] &&
    ! grep -Eq "$PATH_SET_UP" "$HOME/.bashrc" 2>/dev/null; then
    printf "\n# The atlas command, from Atlas's installer\n%s\n" "$PATH_LINE" >>"$HOME/.bashrc" 2>/dev/null || true
  fi
  case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) new_terminal=yes ;; esac
}
