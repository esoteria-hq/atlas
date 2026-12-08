# Why Atlas's Chrome can't start, in words the terminal and the app show, and exit 10 with
# them and the command that fixes it, where one does.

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

# What exit 10 says for chrome_problem: problem_words, problem_detail (a command or Chrome's own
# line) and problem_after in the terminal; problem_line on the machine line; problem_why and
# problem_fix for the app; problem_command, the command that fixes it where one does.
describe_chrome_problem() {
  problem_command=""
  problem_after="Then run this again, and Atlas uses it."
  case "$chrome_problem" in
    blocked)
      blocked_distro=""
      if [ -f "$system_root/etc/os-release" ]; then
        blocked_distro=$(. "$system_root/etc/os-release" 2>/dev/null && echo " ${ID:-} ${ID_LIKE:-} ")
      fi
      problem_why="AppArmor blocks its Chrome"
      case "$blocked_distro" in
        "" | *" debian "* | *" ubuntu "*)
          problem_words=$CHROME_BLOCKED_WORDS
          problem_command=$GOOGLE_CHROME_COMMAND
          problem_fix="This computer's security settings (AppArmor) stop the Chrome Atlas downloads from using its sandbox, and Atlas never browses without one. Install Google Chrome with the command Copy command copies, then run Atlas's install command again."
          ;;
        *)
          problem_words="Atlas can't browse the web yet: this computer's security settings (AppArmor) stop the Chrome Atlas downloads from using its sandbox, and Atlas never browses without one. Install Google Chrome with your system's package manager."
          problem_command=""
          problem_fix="Install Google Chrome with your system's package manager, then run Atlas's install command again."
          ;;
      esac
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
