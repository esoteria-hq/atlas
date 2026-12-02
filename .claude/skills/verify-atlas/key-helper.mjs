// A verify run's stand-in for atlas-helper, so the window shows working voice keys (P45's key-trouble
// line stays for real trouble): the desktop runs it only on a verify run, from ATLAS_VERIFY_HELPER
// (desktop/src/main/verify-run.ts `verifyHelper`). It arms the keys and lets them be suspended,
// and answers every other command as a missing helper would (typing, capture, permissions and
// the rest stay as on a run without a helper), but for the front app: once the run's folder holds
// `front-app` (one line, an app's name), it names that app, so `say --over-app "<name>"` makes a
// press over another app, as the Compose key does, where no native helper runs (the Linux
// container). It never sends a key event. `up --real-helper`
// leaves it out: the app then runs desktop/native/mac/.build/debug/atlas-helper, or shows the
// key-trouble line when none is built.
import { chmodSync, writeFileSync } from "node:fs";
import { join } from "node:path";

export const VERIFY_HELPER_ENV = "ATLAS_VERIFY_HELPER";

const STUB = `#!/bin/sh
# verify-atlas's stand-in key helper (key-helper.mjs): a one-shot use (any argument) fails.
[ $# -gt 0 ] && exit 1
front="$(dirname "$0")/front-app"
while IFS= read -r line; do
  case "$line" in
    *'"cmd":"keys"'*|*'"cmd":"keys-suspend"'*) echo '{"ok":true}' ;;
    *'"cmd":"frontmost"'*)
      if [ -s "$front" ]; then printf '{"ok":true,"app":"%s"}\n' "$(head -n 1 "$front")"
      else echo '{"ok":false,"error":"helper_missing"}'; fi ;;
    *) echo '{"ok":false,"error":"helper_missing"}' ;;
  esac
done
`;

/** Writes the stand-in into the run's folder; its path. */
export function writeKeyHelper(dir) {
  const path = join(dir, "key-helper");
  writeFileSync(path, STUB);
  chmodSync(path, 0o755);
  return path;
}
