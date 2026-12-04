// The floor of a coding job on this Mac: its coding agent runs inside a sandbox-exec profile that
// lets it reach the network and build, read what the user could but for what no command of Atlas's
// reads (Atlas's own folders, the keychain's files, browsers' and password managers' sign-ins,
// cloud and GPG keys, shell startup files, files named as secrets but for the certificate bundles
// tools check sites with and what the job itself wrote in its own folder and temporary folder:
// `../mac-files/off-limits.ts`, `CERTIFICATES`)
// and the user's git and GitHub sign-ins, write only in the job's repository and state folder
// (`REPOSITORY`, `STATE`), the temporary folders and the coding agents' and build tools' own state
// and caches (and make a browser's own empty folder, `BROWSER_FOLDERS`), and never connect to a Unix socket but its own and macOS's name resolver's (a
// daemon's, Docker's or an SSH agent's, would work for it outside the box), hand work to something
// outside the box (Launch Services, Apple events, Shortcuts, a preference write), or run sudo or
// su; Atlas's coding agent also reads none of the user's personal skills.
// Its commands start with a short environment (`boxEnvironment`), none of the user's exported keys
// (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md).
// What macOS does with it is proven on a Mac by tests/main/coding-jobs-box.test.ts.
import { lstatSync, mkdirSync, rmSync } from "node:fs";
import { dirname, join } from "node:path";
import type { MacCodingAgent } from "../../contract/generated";
import {
  offLimitsRules,
  readableRules,
  secretNameRules,
  secretPlaceRules,
} from "../mac-commands/box";
import { offLimitsRoots } from "../mac-files/off-limits";

/** The folders of the job's folder its coding agent writes: the repository, and its own state
 * (OpenCode's, gh's empty sign-in folder). The rest of the job's folder is the app's, which the
 * box only reads: the job's record, its prompts, the coding agent's events and log (written
 * through files the app opens for it) and the transcript, so nothing the job does there can make
 * the app follow a link out of it or trust a record the job wrote. */
export const REPOSITORY = "repo";
export const STATE = "state";
/** Where each job's temporary folder is made (`jobTemp`). */
const TEMPS = "/private/tmp";

export interface JobBoxPlaces {
  /** The job's folder, where it really is. */
  folder: string;
  home: string;
  /** The macOS account's own home, never read from HOME (`../mac-commands/box.ts`). */
  accountHome: string;
  /** Atlas's own folders (its app data, `~/.atlas`), unreadable with the rest. */
  atlasFolders: readonly string[];
  /** Folders in Atlas's own the box still reads: Atlas's coding agent's program. */
  programs: readonly string[];
  /** The temporary folder, where it really is (/private/var/folders/…/T): its parent, the user's
   * own temporary and cache folders, is written too. */
  temp: string;
  /** The job's own temporary folder, its TMPDIR (`jobTemp`): the app makes it private to the job
   * and removes it when the job's run ends, so all in it is what the job wrote, read back by any
   * name as its folder is. */
  ownTemp: string;
  /** Whose coding agent works in the box: the user's Claude Code reads its own sign-in with
   * macOS's `security` command, which the others never run. */
  agent: MacCodingAgent;
}

/** Where a coding agent or a build tool keeps its own state and caches in the home folder: Claude
 * Code's and Codex's own folders, and the caches package managers and Xcode (its builds and
 * simulators) fill as they build. Each may be made, but not the folder it is in. */
const OWN_STATE = [
  ".claude",
  ".codex",
  ".local/state/claude",
  ".local/share/claude",
  ".cache",
  ".npm",
  ".bun/install/cache",
  ".yarn/berry/cache",
  "Library/pnpm",
  "Library/Caches",
  ".cargo/registry",
  ".cargo/git",
  "go/pkg/mod",
  ".gradle/caches",
  ".m2/repository",
  "Library/Developer",
];
/** Where a Chromium browser keeps its own folder (`Google/Chrome`, Playwright's `Chromium`): it
 * won't start on a Mac where it never ran until that folder is there, even when a job gives it a
 * profile folder of its own, so the box may make it, as `<maker>/<browser>` at most, a folder and
 * nothing in it: never a file or a link, and never in Atlas's own folders. */
const BROWSER_FOLDERS = "Library/Application Support";
/** Files Claude Code rewrites in the home folder itself (`.claude.json`, its backups and lock). */
const OWN_FILES = /^\.claude\.json/;
/** The user's git and GitHub sign-ins in the home folder beyond the secret places' SSH keys,
 * `.netrc` and `.git-credentials`: gh's sign-in and git's stored credentials by XDG's place.
 * git's own settings, which name the credential helper, aren't read in the box at all
 * (`signedOut`). */
const SIGN_INS = [".config/gh", ".config/git/credentials"];
/** Where macOS keeps the keychain's files, a secret place: `security` reads them itself, so the
 * user's Claude Code, which reads its own sign-in with it, still may at its homes (a copy
 * elsewhere stays unreadable). */
const KEYCHAINS = "Library/Keychains";
/** Programs that hand out a sign-in: git's credential helpers (osxkeychain, the store, Git
 * Credential Manager), wherever they are installed. */
const CREDENTIAL_HELPERS = String.raw`/git-credential-[^/]*$`;
/** The one Unix socket outside the box a job connects to: macOS's name resolver, which every
 * download looks its host up through. Every other one outside the job's own places is a daemon's
 * that would work for the job outside the box: Docker's or Podman's (a container mounts any
 * folder), an SSH or GPG agent's, tmux's or an editor's (which run commands). */
const RESOLVER = "/private/var/run/mDNSResponder";
/** The shared temporary folders the box writes, where other programs keep their sockets in folders
 * of their own (tmux's /private/tmp/tmux-501, Podman's in the user's temporary folder): none of
 * these folders is moved into the job's own to reach its socket there. */
const SHARED_TEMPS = ["/private/tmp", "/private/var/tmp"];
/** Where OpenCode finds skills in a folder: Claude Code's, the shared agents' and its own. It looks
 * in every folder from the job's repository up to `/` and in the home folder, so above the job's
 * folder they are the user's personal skills (`~/.claude/skills`), which Atlas's coding agent
 * doesn't read: it gets Atlas's coding skills and its repository's. The user's own coding agents
 * keep theirs. */
const SKILL_FOLDERS = String.raw`/\.(claude|agents|opencode)/skills?(/|$)`;
/** The certificate bundles a tool checks a site with, though named as secrets are (`.pem`): the
 * system's (curl, git), Homebrew's and the copies its OpenSSL and GnuTLS link to, and certifi's in
 * any Python environment (pip's own copy among them), by either spelling of the data volume. A
 * file of the user's by another name, or in an off-limits place, stays unreadable. */
const CERTIFICATES = [
  String.raw`^(/System/Volumes/Data)?(/private)?/etc/ssl/cert\.pem$`,
  String.raw`^(/System/Volumes/Data)?/(opt/homebrew|usr/local)/etc/[^/]+/cert\.pem$`,
  String.raw`^(/System/Volumes/Data)?/(opt/homebrew|usr/local)/Cellar/ca-certificates/[^/]+/share/ca-certificates/cacert\.pem$`,
  String.raw`/certifi/cacert\.pem$`,
];
/** macOS's services that run something outside the box: Shortcuts, whose runner runs the user's
 * shortcuts (a shell script among their actions). Launch Services, which opens apps and documents
 * outside the box (a `.command` file runs in Terminal), stays reachable for what Chrome reads and
 * registers as it starts, and refuses the box an open (`lsopen`). */
const OUTSIDE = ["com.apple.siri.VoiceShortcuts.xpc"];
const OUTSIDE_XPC = ["com.apple.WorkflowKit.BackgroundShortcutRunner"];

export function jobBoxProfile(places: JobBoxPlaces): string {
  const { folder, home, temp, agent } = places;
  const writable = [
    join(folder, REPOSITORY),
    join(folder, STATE),
    dirname(temp),
    "/private/tmp",
    "/private/var/tmp",
    "/dev",
    ...OWN_STATE.map((place) => join(home, place)),
  ];
  const ownFiles = `^${escapeRegex(home)}/${OWN_FILES.source.slice(1)}`;
  const readable = [folder, places.ownTemp, ...places.programs].map(
    (place) => `(subpath ${quotedPath(place)})`,
  );
  // Where the job's own sockets are: where it writes that is its alone.
  const own = [join(folder, REPOSITORY), join(folder, STATE), places.ownTemp];
  const inOwn = `(require-any ${own.map((place) => `(subpath ${quotedPath(place)})`).join(" ")})`;
  const sharedTemps = [...SHARED_TEMPS, dirname(temp)]
    .map((place) => `(subpath ${quotedPath(place)})`)
    .join(" ");
  const homes = [...new Set([home, places.accountHome])];
  const browserFolders = homes
    .map((each) => `(regex #"^${escapeRegex(join(each, BROWSER_FOLDERS))}/[^/]+(/[^/]+)?$")`)
    .join(" ");
  const atlasOwn = places.atlasFolders.map((place) => `(subpath ${quotedPath(place)})`).join(" ");
  return [
    "(version 1)",
    "(allow default)",
    "(deny file-write*)",
    `(allow file-write* ${writable.map((place) => `(subpath ${quotedPath(place)})`).join(" ")} (regex #"${ownFiles}"))`,
    `(allow file-write-create (require-all (vnode-type DIRECTORY) (require-any ${browserFolders})${atlasOwn ? ` (require-not (require-any ${atlasOwn}))` : ""}))`,
    "(deny user-preference-write)",
    ...secretNameRules(),
    `(allow file-read* ${CERTIFICATES.map((regex) => `(regex #"${regex}")`).join(" ")})`,
    ...secretPlaceRules(),
    ...(agent === "claude_code" ? readableRules(homes.map((each) => join(each, KEYCHAINS))) : []),
    ...offLimitsRules(unreadable(places)),
    // The last rule that matches wins: the job's own folder and temporary folder read, a .env in
    // its repository or a certificate bundle pip copied to its TMPDIR (`tmp…cacert.pem`) too. A
    // link there to a file of the user's is read where it leads, and a hard link to one the box
    // can't read is refused, so neither reads anything of the user's.
    `(allow file-read* ${readable.join(" ")})`,
    ...(agent === "atlas" ? [`(deny file-read* (regex #"${skillsAbove(folder)}"))`] : []),
    `(deny process-exec (regex #"${CREDENTIAL_HELPERS}")${agent === "claude_code" ? "" : ' (literal "/usr/bin/security")'})`,
    "(deny network-outbound (remote unix-socket))",
    `(allow network-outbound (remote unix-socket (path-literal ${quotedPath(RESOLVER)})) ${own.map((place) => `(remote unix-socket (path-regex #"^${escapeRegex(place)}/"))`).join(" ")})`,
    // A socket is checked where it is when the job connects, so none comes into the job's own
    // places from outside: no socket is moved, linked or removed outside them, nor a folder in
    // the shared temporary folders (so Chrome's single-instance socket, which it makes in the
    // user's temporary folder whatever TMPDIR says, stays there when it quits).
    `(deny file-write-unlink file-link (require-all (vnode-type SOCKET) (require-not ${inOwn})))`,
    `(deny file-write-unlink (require-all (vnode-type DIRECTORY) (require-any ${sharedTemps}) (require-not ${inOwn})))`,
    `(deny mach-lookup ${OUTSIDE.map((name) => `(global-name ${quotedPath(name)})`).join(" ")} ${OUTSIDE_XPC.map((name) => `(xpc-service-name ${quotedPath(name)})`).join(" ")})`,
    "(deny lsopen)",
    "(deny appleevent-send)",
    '(deny process-exec (literal "/usr/bin/sudo") (literal "/usr/bin/su") (literal "/usr/bin/login"))',
  ].join("\n");
}

/** Where the box reads nothing besides the secret places: the places off-limits at a home folder
 * from both homes with Atlas's own folders, and the git and GitHub sign-ins. */
function unreadable({ home, accountHome, atlasFolders }: JobBoxPlaces): string[] {
  return [
    ...offLimitsRoots(home, accountHome, atlasFolders),
    ...[...new Set([home, accountHome])].flatMap((each) =>
      SIGN_INS.map((place) => join(each, place)),
    ),
  ];
}

/** The user's environment a job's commands get, by name: where their programs are, their language and time zone, and how they reach the network (a proxy, their
 * certificates). Nothing else they export (API keys, cloud and package sign-ins, GitHub tokens, an
 * SSH agent) reaches the box. */
const SHARED =
  /^(HOME|USER|LOGNAME|SHELL|PATH|TERM|TZ|LANG|LC_[A-Z]+|__CF_USER_TEXT_ENCODING|SSL_CERT_(FILE|DIR)|NODE_EXTRA_CA_CERTS|(HTTPS?|ALL|NO)_PROXY|(https?|all|no)_proxy)$/;
/** What the user's own coding agent reads its sign-in or settings from, given to it alone:
 * Claude Code's key or token, Codex's key. Atlas's coding agent's relay token never enters the box
 * (`relay.ts`). */
const AGENTS_OWN: Record<MacCodingAgent, RegExp | null> = {
  atlas: null,
  claude_code: /^(ANTHROPIC|CLAUDE)_/,
  codex: /^(OPENAI|CODEX)_/,
};

/** The environment every command of the job starts with: the short list of the user's (`SHARED`,
 * and their own coding agent's sign-in), git told to read none of their own or the system's
 * settings (where the credential helper is named; the job's repository keeps their name and
 * email) and to ask no one for a password, gh to look for its sign-in in a folder of the job's
 * own `state`, which has none, and its temporary files kept in a folder of its own (`temp`,
 * `jobTemp`): OpenCode tells its model to prefer `$TMPDIR/opencode` over /tmp, so what one job
 * leaves there is never another's. */
export function boxEnvironment(
  user: Record<string, string | undefined>,
  agent: MacCodingAgent,
  state: string,
  temp: string,
): Record<string, string> {
  const own = AGENTS_OWN[agent];
  const kept = Object.entries(user).flatMap(([name, value]): [string, string][] =>
    value !== undefined && (SHARED.test(name) || own?.test(name)) ? [[name, value]] : [],
  );
  return {
    ...Object.fromEntries(kept),
    GIT_CONFIG_GLOBAL: "/dev/null",
    GIT_CONFIG_NOSYSTEM: "1",
    GIT_TERMINAL_PROMPT: "0",
    GCM_INTERACTIVE: "never",
    GH_PROMPT_DISABLED: "1",
    GH_CONFIG_DIR: join(state, "gh"),
    TMPDIR: temp,
  };
}

/** The job's temporary folder: `/private/tmp/atlas-<the first 12 hex of its id>`, or in `temps`
 * when given. Not in the job's folder, whose path is too long: macOS caps a Unix socket's path at
 * 104 bytes, and tools that make one in $TMPDIR (Python's multiprocessing among them) assume a
 * folder as short as macOS's own. */
export function jobTemp(jobId: string, temps = TEMPS): string {
  return join(temps, `atlas-${jobId.replace(/^job-/, "").slice(0, 12)}`);
}

/** The job's temporary folder can't be its own: something else is at its place in the shared
 * /private/tmp. */
export class TempRefused extends Error {}

/** Makes the job's temporary folder before its coding agent starts, open to the app's user alone,
 * or takes the one an earlier run left; refuses (`TempRefused`) a link, or a folder someone else
 * made or others can open. /private/tmp is sticky: once checked, no one else can swap it. */
export function makeTemp(temp: string): void {
  try {
    mkdirSync(temp, { mode: 0o700 });
  } catch (error) {
    if (!(error instanceof Error && "code" in error && error.code === "EEXIST")) throw error;
  }
  if (!isOwnTemp(temp)) {
    throw new TempRefused(
      "The job's temporary folder was already there and isn't Atlas's own, so the job didn't start.",
    );
  }
}

/** Removes the job's temporary folder and everything in it, unless what is at its place isn't
 * the app's own (`makeTemp` refused it). */
export function removeTemp(temp: string): void {
  if (isOwnTemp(temp)) rmSync(temp, { recursive: true, force: true });
}

function isOwnTemp(temp: string): boolean {
  try {
    const found = lstatSync(temp);
    return found.isDirectory() && found.uid === process.getuid?.() && (found.mode & 0o077) === 0;
  } catch {
    return false;
  }
}

/** The skills folders of every folder above the job's, the home folder and `/` among them, as one
 * regex nesting each step down (`^(/Users(/dana(/Atlas)?)?)?/…`): one alternative a folder can
 * pass the 1,024 characters sandbox-exec reads in a string. */
function skillsAbove(folder: string): string {
  const steps = dirname(folder).split("/").filter(Boolean);
  const above = steps.reduceRight((below, step) => `(/${escapeRegex(step)}${below})?`, "");
  return `^${above}${SKILL_FOLDERS}`;
}

function quotedPath(text: string): string {
  return `"${text.replace(/\\/g, "\\\\").replace(/"/g, '\\"')}"`;
}

function escapeRegex(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\"]/g, "\\$&");
}
