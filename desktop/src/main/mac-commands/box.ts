// The sealed box a command runs in on this Mac: a sandbox-exec profile
// (docs/adr/2026-10-23-atlas-runs-read-only-commands-on-the-mac-inside-a-box.md).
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
  /**
   * The macOS account's own home, never HOME, which Atlas may have been started with a stand-in of.
   */
  accountHome: string;
  atlasFolders: readonly string[];
}

// Any other macOS service (preferences, pasteboard, launchd, Keychain) can act or reveal a secret.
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

/** Refuses reading a secret place (`.ssh`, `.aws`, `Library/Keychains`…) at any depth; a name
 * matches whole, so `my.aws` stays readable. */
export function secretPlaceRules(): string[] {
  return SECRETS.map((place) => readingRule("deny", `/${caseless(escapeRegex(place))}(/|$)`));
}

/** The rules that refuse reading any file named as a secret is. The coding job's box lets a
 * certificate bundle by such a name through after them, and the secret and off-limits places
 * still win (`../coding-jobs/box.ts`). */
export function secretNameRules(): string[] {
  return SECRET_NAME_PATTERNS.map((name) => readingRule("deny", `/${caseless(name)}$`));
}

export function offLimitsRules(roots: readonly string[]): string[] {
  return roots.map((root) => readingRule("deny", placeRegex(root)));
}

/**
 * Lets each of `roots` be read after all, by the same spellings, but for a file named as a secret.
 */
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

function quoted(text: string): string {
  return `"${text.replace(/\\/g, "\\\\").replace(/"/g, '\\"')}"`;
}

function escapeRegex(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

// A sandbox profile's regexes take no flags.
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
