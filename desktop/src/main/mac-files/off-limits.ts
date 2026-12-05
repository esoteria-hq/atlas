// Where passwords and sign-ins are kept on this Mac, and where macOS or a shell runs what it
// finds (launch agents, shell startup files): off-limits to Files whatever the user asks
// (docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md) and unreadable to
// Commands' box (docs/adr/2026-10-23-atlas-runs-read-only-commands-on-the-mac-inside-a-box.md).
// Where keys and sign-ins are kept is off-limits at any depth (a project's .ssh, a copy of an old
// home folder among the user's documents), to Files, Commands' box and a coding job's box alike,
// as on the engine's own Device (atlas/devices/local_folders.py), the names the Mac and the engine
// share read from one list (atlas/devices/off_limits.json); the places a shell or macOS runs from
// only at a home folder.
// Checked on where a path really is, so a link into one of these is off-limits too, and on
// /System/Volumes/Data's spelling of the same place. macOS compares names without case.
// Atlas started with a stand-in HOME (a verify run's `--files`) still guards the account's own home
// and reaches only the stand-in (docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md).
import { realpathSync } from "node:fs";
import { basename, join, posix } from "node:path";
import shared from "../../../../atlas/devices/off_limits.json";

/** Off-limits at any depth: the names every platform shares, and this Mac's keychains, browsers'
 * profiles and password managers as they are under a home folder. Commands' box and a coding
 * job's box refuse them at any depth too. */
export const SECRETS: readonly string[] = [
  ...shared.secrets,
  "Library/Keychains",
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
];
/** Off-limits only at a home folder, by names a project uses too: Docker's and Atlas's own folders
 * and what a shell runs as it starts (`shared.at_roots`), and where macOS starts what it finds at
 * login. A file Atlas put there would run as the user. */
const AT_HOME: readonly string[] = [...shared.at_roots, "Library/LaunchAgents"];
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

/** Every place off-limits from a root, as a path from the root: the places off-limits at a home
 * folder under `home` (HOME, `~` in every path) and under `accountHome` (the macOS account's own
 * home, never read from HOME; the same folder unless Atlas was started with a stand-in HOME), the
 * system's keychains, and Atlas's own `atlasFolders`. The secret places, off-limits at any depth,
 * are `SECRETS`, apart. */
export function offLimitsRoots(
  home: string,
  accountHome: string,
  atlasFolders: readonly string[],
): string[] {
  const homes = [...new Set([home, accountHome])];
  // Places on a Mac, matched by "/" here and in a box's profile, so joined as macOS joins them.
  return [
    ...homes.flatMap((folder) => AT_HOME.map((place) => posix.join(folder, place))),
    ...SYSTEM,
    ...atlasFolders,
  ];
}

/** Whether a real path is off-limits: below a secret place at any depth, in one of the places
 * above at a home folder or where such a place of the home folder's own (a dotfile) links to, in
 * Atlas's own `atlasFolders`, or named as a secret is. With a stand-in `home` (not
 * `accountHome`), anything outside it is off-limits too, so a run started that way never reaches
 * the account's own files or drives. */
export function offLimitsOn(
  home: string,
  atlasFolders: readonly string[],
  accountHome: string,
): (real: string) => boolean {
  const roots = [
    ...offLimitsRoots(home, accountHome, atlasFolders),
    ...linkedFrom([...new Set([home, accountHome])]),
  ].map((root) => root.toLowerCase());
  const standIn = home.toLowerCase() === accountHome.toLowerCase() ? null : home.toLowerCase();
  const within = (path: string, root: string) => path === root || path.startsWith(`${root}/`);
  return (real) => {
    const onDataVolume = `${DATA_VOLUME.toLowerCase()}/`;
    const lower = real.toLowerCase();
    const path = lower.startsWith(onDataVolume) ? lower.slice(DATA_VOLUME.length) : lower;
    return (
      roots.some((root) => within(path, root)) ||
      isSecret(real) ||
      (standIn !== null && !within(path, standIn))
    );
  };
}

const SECRET_PLACES = SECRETS.map((place) => place.toLowerCase().split("/"));

/** Whether a path is below a secret place at any depth, or named as a secret is: off-limits
 * wherever it is, whatever the home folder. */
export function isSecret(path: string): boolean {
  const names = path.toLowerCase().split("/");
  return (
    names.some((_, at) =>
      SECRET_PLACES.some((place) => place.every((name, next) => names[at + next] === name)),
    ) || SECRET_NAMES.some((secret) => secret.test(basename(path)))
  );
}

/** Where each shared place at `homes` really is when it is a link (a ~/.ssh kept in Dropbox, a
 * ~/.zshrc in a dotfiles folder), so what it leads to is off-limits too. Only the shared names,
 * all in the home folder itself: following ~/Library's could bring up macOS's prompt for another
 * app's data. */
function linkedFrom(homes: readonly string[]): string[] {
  return homes.flatMap((home) =>
    [...shared.secrets, ...shared.at_roots].flatMap((place) => {
      const named = join(home, place);
      try {
        const real = realpathSync(named);
        return real === named ? [] : [real];
      } catch {
        return [];
      }
    }),
  );
}
