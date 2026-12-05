# install.sh's shared steps: what it says (its --machine lines), how it runs a program,
# and the one way it fetches a pinned download.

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

absolute_dir() { (cd "$1" 2>/dev/null && pwd -P); }
sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi
}

# The one way a pinned download is fetched: $1 downloaded to file $3 and kept only when its SHA-256
# is $2. Ends 1 when it didn't download and 2 when it isn't the one Atlas pins, for the caller to
# say with what it was getting.
fetch_pinned() {
  quietly download -fsSL --retry 3 -o "$3" "$1" || return 1
  [ "$(sha256_of "$3")" = "$2" ] || return 2
}
