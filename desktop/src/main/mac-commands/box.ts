// The sealed box a command runs in on this Mac: a sandbox-exec profile that lets it read anything
// but where passwords and sign-ins are kept, write only its scratch folder, and reach no network,
// no other app and no macOS service that would change the Mac on its behalf
// (docs/adr/2026-10-23-atlas-runs-read-only-commands-on-the-mac-inside-a-box.md). What macOS does
// with it is proven on a Mac by tests/main/mac-commands-box.test.ts.
import {
  DATA_VOLUME,
  offLimitsRoots,
  SECRET_NAME_PATTERNS,
  SECRETS,
} from "../mac-files/off-limits";

export interface BoxPlaces {
  /** The run's own folder, where it really is (/private/var/…, not the /var link). */
  scratch: string;
  home: string;
  /** The macOS account's own home, never read from HOME: `home` unless Atlas was started with a
   * stand-in HOME, whose account's places stay unreadable too. */
  accountHome: string;
  /** Atlas's own folders, unreadable with the rest. */
  atlasFolders: readonly string[];
}

/** The macOS services a command may still ask: user and group names (whoami, ls -l) and
 * Spotlight (mdfind). Any other (preferences, the pasteboard, Launch Services, launchd, the
 * Keychain) can change the Mac or reveal a secret on a command's behalf. */
const SERVICES = ["com.apple.system.opendirectoryd.libinfo", "com.apple.metadata.mds"];

export function boxProfile({ scratch, home, accountHome, atlasFolders }: BoxPlaces): string {
  return [
    "(version 1)",
    "(allow default)",
    "(deny file-write*)",
    `(allow file-write* (subpath ${quoted(scratch)}) (literal "/dev/null") (literal "/dev/tty") (subpath "/dev/fd"))`,
    "(deny network*)",
    "(deny appleevent-send)",
    "(deny mach-lookup)",
    `(allow mach-lookup (global-name ${SERVICES.map(quoted).join(" ")}))`,
    "(deny signal (target others))",
    ...unreadableRules(offLimitsRoots(home, accountHome, atlasFolders)),
  ].join("\n");
}

/** The rules that refuse reading each of `roots` and everything in it, any secret place at any
 * depth, and any file named as a secret is (`off-limits.ts`), in either letter case and by the
 * data volume's spelling too. */
export function unreadableRules(roots: readonly string[]): string[] {
  return [...secretNameRules(), ...secretPlaceRules(), ...offLimitsRules(roots)];
}

/** The rules that refuse reading a secret place (`.ssh`, `.aws`, `Library/Keychains`…) and
 * everything in it wherever it is: a project's, a copy of an old home's among the user's
 * documents, on another volume. A name is matched whole, so `.docker/Dockerfile` or `my.aws` stay
 * readable. */
export function secretPlaceRules(): string[] {
  return SECRETS.map((place) => readingRule("deny", `/${caseless(escapeRegex(place))}(/|$)`));
}

/** The rules that refuse reading any file named as a secret is. The coding job's box lets a
 * certificate bundle by such a name through after them, and the secret and off-limits places
 * still win (`../coding-jobs/box.ts`). */
export function secretNameRules(): string[] {
  return SECRET_NAME_PATTERNS.map((name) => readingRule("deny", `/${caseless(name)}$`));
}

/** The rules that refuse reading each of `roots` and everything in it. */
export function offLimitsRules(roots: readonly string[]): string[] {
  return roots.map((root) => readingRule("deny", placeRegex(root)));
}

/** The rules that let each of `roots` and everything in it be read after all, by the same
 * spellings, but for a file in it named as a secret: the coding job's box gives the user's Claude
 * Code its own keychain's files this way. */
export function readableRules(roots: readonly string[]): string[] {
  return roots.flatMap((root) => [
    readingRule("allow", placeRegex(root)),
    ...SECRET_NAME_PATTERNS.map((name) =>
      readingRule("deny", `${rootRegex(root)}/(.*/)?${caseless(name)}$`),
    ),
  ]);
}

function placeRegex(root: string): string {
  return `${rootRegex(root)}(/|$)`;
}

function rootRegex(root: string): string {
  return `^(${caseless(escapeRegex(DATA_VOLUME))})?${caseless(escapeRegex(root))}`;
}

function readingRule(verdict: "allow" | "deny", regex: string): string {
  return `(${verdict} file-read* (regex #"${regex.replace(/"/g, '\\"')}"))`;
}

/** A string in the profile's own quoting. */
function quoted(text: string): string {
  return `"${text.replace(/\\/g, "\\\\").replace(/"/g, '\\"')}"`;
}

function escapeRegex(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** A regex matching its letters in either case (the profile's regexes take no flags); an escaped
 * character is kept as it is. */
function caseless(regex: string): string {
  let out = "";
  for (let at = 0; at < regex.length; at += 1) {
    const char = regex.charAt(at);
    if (char === "\\") {
      out += char + regex.charAt(at + 1);
      at += 1;
    } else if (/[a-z]/i.test(char)) {
      out += `[${char.toLowerCase()}${char.toUpperCase()}]`;
    } else {
      out += char;
    }
  }
  return out;
}
