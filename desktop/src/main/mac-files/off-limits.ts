// Where passwords and sign-ins are kept on this Mac, and where macOS or a shell runs what it
// finds (launch agents, shell startup files): off-limits to Files whatever the user asks
// (docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md) and unreadable to
// Commands' box (docs/adr/2026-10-23-atlas-runs-read-only-commands-on-the-mac-inside-a-box.md).
// Checked on where a path really is, so a link into one of these is off-limits too, and on
// /System/Volumes/Data's spelling of the same place. macOS compares names without case.
// Atlas started with a stand-in HOME (a verify run's `--files`) still guards the account's own home
// and reaches only the stand-in (docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md).
import { basename, join } from "node:path";

/** From a home folder. */
const IN_HOME = [
  "Library/Keychains",
  ".ssh",
  ".gnupg",
  ".aws",
  ".config/gcloud",
  ".netrc",
  ".atlas",
  // Browsers' profiles: saved passwords, cookies and sign-ins. Atlas's own Chrome (a self-hosted
  // Atlas's) keeps its profile in <ATLAS_HOME>/atlas-chrome, off-limits with Atlas's own folders.
  "Library/Safari",
  "Library/Cookies",
  "Library/Containers/com.apple.Safari",
  "Library/Application Support/Google/Chrome",
  "Library/Application Support/Arc",
  "Library/Application Support/BraveSoftware",
  "Library/Application Support/Microsoft Edge",
  "Library/Application Support/Firefox",
  // Password managers.
  "Library/Application Support/1Password",
  "Library/Group Containers/2BUA8C4S2C.com.1password",
  "Library/Containers/com.1password.1password",
  "Library/Application Support/Bitwarden",
  "Library/Containers/com.bitwarden.desktop",
  "Library/Application Support/Dashlane",
  "Library/Application Support/Keeper Password Manager",
  "Library/Application Support/LastPass",
  // Where macOS or a shell runs what it finds: a file Atlas put there would run as the user.
  "Library/LaunchAgents",
  ".zshenv",
  ".zprofile",
  ".zshrc",
  ".zlogin",
  ".bash_profile",
  ".bashrc",
  ".profile",
];
const SYSTEM = ["/Library/Keychains"];
/** macOS's data volume, by which every path is also reached: /System/Volumes/Data/Users/… */
export const DATA_VOLUME = "/System/Volumes/Data";
/** Names of files that are keys and secrets, each matching a whole name, without case: SSH keys,
 * certificates' private halves, .env files. Not `.key`, which is Keynote's. Sources rather than
 * RegExps so that Commands' box can match them too. */
export const SECRET_NAME_PATTERNS: readonly string[] = [
  "id_(rsa|dsa|ecdsa|ed25519)[^/]*",
  "[^/]*\\.(pem|p12|pfx)",
  "\\.env(\\.[^/]*)?",
];
const SECRET_NAMES = SECRET_NAME_PATTERNS.map((pattern) => new RegExp(`^${pattern}$`, "i"));

/** Every off-limits place as a path from the root: the places above under `home` (HOME, `~` in
 * every path) and under `accountHome` (the macOS account's own home, never read from HOME; the
 * same folder unless Atlas was started with a stand-in HOME), and Atlas's own `atlasFolders`. */
export function offLimitsRoots(
  home: string,
  accountHome: string,
  atlasFolders: readonly string[],
): string[] {
  const homes = [...new Set([home, accountHome])];
  return [
    ...homes.flatMap((folder) => IN_HOME.map((place) => join(folder, place))),
    ...SYSTEM,
    ...atlasFolders,
  ];
}

/** Whether a real path is off-limits: in one of the places above or Atlas's own `atlasFolders`,
 * or named as a secret is. With a stand-in `home` (not `accountHome`), anything outside it is
 * off-limits too, so a run started that way never reaches the account's own files or drives. */
export function offLimitsOn(
  home: string,
  atlasFolders: readonly string[],
  accountHome: string,
): (real: string) => boolean {
  const roots = offLimitsRoots(home, accountHome, atlasFolders).map((root) => root.toLowerCase());
  const standIn = home.toLowerCase() === accountHome.toLowerCase() ? null : home.toLowerCase();
  const within = (path: string, root: string) => path === root || path.startsWith(`${root}/`);
  return (real) => {
    const onDataVolume = `${DATA_VOLUME.toLowerCase()}/`;
    const lower = real.toLowerCase();
    const path = lower.startsWith(onDataVolume) ? lower.slice(DATA_VOLUME.length) : lower;
    const name = basename(real);
    return (
      roots.some((root) => within(path, root)) ||
      SECRET_NAMES.some((secret) => secret.test(name)) ||
      (standIn !== null && !within(path, standIn))
    );
  };
}
