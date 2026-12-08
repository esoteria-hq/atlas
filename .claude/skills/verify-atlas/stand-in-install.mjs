// `up --self-hosted`: the app treats the run's engine as the Atlas this computer's installer set up.
// client.json says self_hosted (startDesktop), and ATLAS_INSTALL_DIR points the app at this stand-in
// install folder: the marker and port the app's `installedHere` reads, and an `atlas` that runs
// this checkout's, so Signed out's Sign in on this computer runs a real `atlas setup` on the run's
// profile (desktop/src/main/self-hosting/sign-in-here.ts).
import { chmodSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const REPO = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..", "..");
const quoted = (text) => `'${text.replaceAll("'", `'\\''`)}'`;

/** client.json's key, null without one (signed out). */
export function selfHostedKey(home) {
  try {
    const token = JSON.parse(readFileSync(join(home, "client.json"), "utf8")).token;
    return typeof token === "string" && token ? token : null;
  } catch {
    return null;
  }
}

export function writeStandInInstall(dir, enginePort) {
  const install = join(dir, "stand-in-install");
  const bin = join(install, "code", ".venv", "bin");
  mkdirSync(bin, { recursive: true });
  writeFileSync(join(install, ".atlas-install"), "");
  writeFileSync(join(install, "settings"), `port=${enginePort}\n`);
  const atlas = join(bin, "atlas");
  writeFileSync(atlas, `#!/bin/sh\ncd ${quoted(REPO)} && exec uv run atlas "$@"\n`);
  chmodSync(atlas, 0o755);
  return install;
}
