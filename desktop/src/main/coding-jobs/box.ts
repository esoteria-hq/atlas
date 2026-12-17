// The floor of a coding job on this Mac: its coding agent runs inside a sandbox-exec profile that
// reaches the network and builds, but reads no secret place, writes only the job's own folders and
// tools' caches, and hands no work outside the box
// (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md). What macOS does with it is
// proven on a Mac by tests/main/coding-jobs-box.test.ts.
import { existsSync, lstatSync, mkdirSync, realpathSync, rmSync } from "node:fs";
import { dirname, join } from "node:path/posix";
import type { MacCodingAgent } from "../../contract/generated";
import {
  offLimitsRules,
  readableRules,
  secretNameRules,
  secretPlaceRules,
} from "../mac-commands/box";
import { hasSandboxExec, SANDBOX_EXEC } from "../mac-commands/run";
import { offLimitsRoots } from "../mac-files/off-limits";
import { safeHarnessStateDirs } from "./harness-sandbox";
import type { JobBox } from "./job-box";

/** The job folder's repository; the rest of the job's folder is the app's, which the box only
 * reads, so the job can't make the app follow a link out of it or trust a record it wrote. */
export const REPOSITORY = "repo";
export const STATE = "state";
/** The file in the job's folder that names what the job's git leaves out of commits (the files it
 * is handed, the screenshots it saves): the app's own, never the repository's `info/exclude`,
 * which a side copy shares with the user's checkout. */
export const EXCLUDES = "excludes";
/** Where each job's temporary folder is made (`jobTemp`): the shared /tmp, on a Mac where it
 * really is, as the box's profile names it. */
const TEMPS = process.platform === "darwin" ? "/private/tmp" : "/tmp";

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
   * and removes it with the job, so all in it is what the job wrote, read back by any name as its
   * folder is. */
  ownTemp: string;
  /** Whose coding agent works in the box: the user's Claude Code reads its own sign-in with
   * macOS's `security` command, which the others never run. */
  agent: MacCodingAgent;
  /** The Project folder whose side copy the job works in; none for a clone or a new project. */
  project?: ProjectGit | null;
  /** Resolved real path of a local Project folder when running in `workspace_mode: "direct"`. */
  direct?: string | null | undefined;
  /** Validated relative dotfolders under HOME for a custom ACP harness (`agent === "acp"`). */
  stateDirs?: readonly string[] | undefined;
  /** True when Pi runs through Atlas's Model Relay (isolated from `~/.pi` and user env keys). */
  relayed?: boolean | undefined;
}

/** A Mac's box for coding jobs: sandbox-exec with the job's profile (`jobBoxProfile`), or the
 * refusal where this Mac has no sandbox-exec. */
export function macJobBox(
  computer: Pick<JobBoxPlaces, "home" | "accountHome" | "atlasFolders" | "programs" | "temp">,
  sandboxed: () => boolean = hasSandboxExec,
): JobBox {
  return {
    around: ({ folder, agent, temp, project, direct, stateDirs, relayed }) =>
      sandboxed()
        ? {
            program: SANDBOX_EXEC,
            args: [
              "-p",
              jobBoxProfile({
                ...computer,
                // Not made yet when a job's start is checked.
                folder: existsSync(folder) ? realpathSync(folder) : folder,
                ownTemp: temp,
                agent,
                project,
                direct,
                stateDirs,
                relayed,
              }),
            ],
          }
        : {
            refused:
              "This Mac has no sandbox-exec to seal a coding job in, so the job didn't start.",
          },
    holdsAll: false,
  };
}

/** What the box knows of a Project folder a job works in a side copy of, each where it really
 * is: the user's checkout, the git folder it shares with every worktree of it (`common`), the
 * side copy's own folder in it (`admin`, `worktrees/<name>`, none until it is made). */
export interface ProjectGit {
  checkout: string;
  common: string;
  admin: string | null;
  /** The branches the project's other worktrees have checked out as the box is made (the user's
   * checkout's, another job's side copy's), which the job's git may read but never move: git
   * refuses a second checkout of one, but `update-ref` would move it under that worktree's
   * files. */
  held: string[];
}

const AGENTS_STATE: Record<MacCodingAgent, readonly string[]> = {
  atlas: [],
  pi: [".pi"],
  claude_code: [".claude", ".local/state/claude", ".local/share/claude"],
  codex: [".codex"],
  acp: [],
};
const CACHES = [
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
// A Chromium browser won't start on a Mac where it never ran until its own folder is there, so the
// box may make it (`<maker>/<browser>`), a folder and nothing in it.
const BROWSER_FOLDERS = "Library/Application Support";
/** Files Claude Code rewrites in the home folder itself (`.claude.json`, its backups and lock). */
const OWN_FILES = /^\.claude\.json/;
// `security` reads the keychain's files itself, so Claude Code, which reads its sign-in with it,
// still may.
const KEYCHAINS = "Library/Keychains";
const CREDENTIAL_HELPERS = String.raw`/git-credential-[^/]*$`;
// macOS's name resolver, every download's lookup; every other socket outside is a daemon's that
// would work for the job outside the box (Docker, an SSH agent, tmux).
const RESOLVER = "/private/var/run/mDNSResponder";
const SHARED_TEMPS = ["/private/tmp", "/private/var/tmp"];
// OpenCode looks for skills in every folder from the repository up to `/` and in the home folder,
// so above the job's folder they are the user's personal skills, which Atlas's coding agent skips.
const SKILL_FOLDERS = String.raw`/\.(claude|agents|opencode)/skills?(/|$)`;
// Certificate bundles tools check sites with, though named as secrets are (`.pem`).
const CERTIFICATES = [
  String.raw`^(/System/Volumes/Data)?(/private)?/etc/ssl/cert\.pem$`,
  String.raw`^(/System/Volumes/Data)?/(opt/homebrew|usr/local)/etc/[^/]+/cert\.pem$`,
  String.raw`^(/System/Volumes/Data)?/(opt/homebrew|usr/local)/Cellar/ca-certificates/[^/]+/share/ca-certificates/cacert\.pem$`,
  String.raw`/certifi/cacert\.pem$`,
];
// Shortcuts' runner runs the user's shortcuts outside the box; Launch Services stays reachable for
// what Chrome reads as it starts, and refuses the box an open.
const OUTSIDE = ["com.apple.siri.VoiceShortcuts.xpc"];
const OUTSIDE_XPC = ["com.apple.WorkflowKit.BackgroundShortcutRunner"];

export function jobBoxProfile(places: JobBoxPlaces): string {
  const { folder, home, temp, agent } = places;
  const repoPlace = places.direct ?? join(folder, REPOSITORY);
  const agentState = places.relayed && agent === "pi" ? [] : AGENTS_STATE[agent];
  const acpStateDirs = agent === "acp" ? safeHarnessStateDirs(places.stateDirs) : [];
  const writable = [
    repoPlace,
    join(folder, STATE),
    dirname(temp),
    "/private/tmp",
    "/private/var/tmp",
    "/dev",
    ...[...CACHES, ...agentState, ...acpStateDirs].map((place) => join(home, place)),
  ];
  const ownFiles =
    agent === "claude_code" ? ` (regex #"^${escapeRegex(home)}/${OWN_FILES.source.slice(1)}")` : "";
  const readable = [
    folder,
    ...(places.direct ? [places.direct] : []),
    places.ownTemp,
    ...places.programs,
    ...(places.project && !places.direct ? [places.project.common] : []),
  ].map((place) => `(subpath ${quotedPath(place)})`);
  const own = [repoPlace, join(folder, STATE), places.ownTemp];
  const inOwn = `(require-any ${own.map((place) => `(subpath ${quotedPath(place)})`).join(" ")})`;
  const sharedTemps = [...SHARED_TEMPS, dirname(temp)]
    .map((place) => `(subpath ${quotedPath(place)})`)
    .join(" ");
  const homes = [...new Set([home, places.accountHome])];
  const otherAgentFolders = Object.entries(AGENTS_STATE)
    .filter(([each]) => each !== agent || (places.relayed && agent === "pi"))
    .flatMap(([, folders]) => homes.flatMap((each) => folders.map((place) => join(each, place))));
  const otherClaudeFiles =
    agent === "claude_code"
      ? []
      : homes.map(
          (each) =>
            `(deny file-read* (regex #"^(/System/Volumes/Data)?${escapeRegex(each)}/${OWN_FILES.source.slice(1)}"))`,
        );
  const browserFolders = homes
    .map((each) => `(regex #"^${escapeRegex(join(each, BROWSER_FOLDERS))}/[^/]+(/[^/]+)?$")`)
    .join(" ");
  const atlasOwn = places.atlasFolders.map((place) => `(subpath ${quotedPath(place)})`).join(" ");
  return [
    "(version 1)",
    "(allow default)",
    "(deny file-write*)",
    `(allow file-write* ${writable.map((place) => `(subpath ${quotedPath(place)})`).join(" ")}${ownFiles})`,
    `(allow file-write-create (require-all (vnode-type DIRECTORY) (require-any ${browserFolders})${atlasOwn ? ` (require-not (require-any ${atlasOwn}))` : ""}))`,
    "(deny user-preference-write)",
    ...secretNameRules(),
    `(allow file-read* ${CERTIFICATES.map((regex) => `(regex #"${regex}")`).join(" ")})`,
    ...secretPlaceRules(),
    ...(agent === "claude_code" ? readableRules(homes.map((each) => join(each, KEYCHAINS))) : []),
    ...offLimitsRules([
      ...offLimitsRoots(home, places.accountHome, places.atlasFolders),
      ...otherAgentFolders,
    ]),
    ...otherClaudeFiles,
    // The last rule that matches wins; a link is read where it leads, and a hard link to a file the
    // box
    // can't read is refused.
    `(allow file-read* ${readable.join(" ")})`,
    ...(places.project && !places.direct ? projectGitRules(places.project) : []),
    ...(agent === "atlas" ? [`(deny file-read* (regex #"${skillsAbove(folder)}"))`] : []),
    `(deny process-exec (regex #"${CREDENTIAL_HELPERS}")${agent === "claude_code" ? "" : ' (literal "/usr/bin/security")'})`,
    "(deny network-outbound (remote unix-socket))",
    `(allow network-outbound (remote unix-socket (path-literal ${quotedPath(RESOLVER)})) ${own.map((place) => `(remote unix-socket (path-regex #"^${escapeRegex(place)}/"))`).join(" ")})`,
    // A socket is checked where it is when the job connects, so none moves into the job's own
    // places.
    `(deny file-write-unlink file-link (require-all (vnode-type SOCKET) (require-not ${inOwn})))`,
    // Nor a shared-temp folder: Chrome makes its one-instance socket there whatever TMPDIR says.
    `(deny file-write-unlink (require-all (vnode-type DIRECTORY) (require-any ${sharedTemps}) (require-not ${inOwn})))`,
    `(deny mach-lookup ${OUTSIDE.map((name) => `(global-name ${quotedPath(name)})`).join(" ")} ${OUTSIDE_XPC.map((name) => `(xpc-service-name ${quotedPath(name)})`).join(" ")})`,
    "(deny lsopen)",
    "(deny appleevent-send)",
    '(deny process-exec (literal "/usr/bin/sudo") (literal "/usr/bin/su") (literal "/usr/bin/login"))',
  ].join("\n");
}

/** What a job in a side copy of a Project folder may write of the project's git folder (C): all of
 * it, so git works there as anywhere (loose refs, logs, objects, a stash, a rebase), but for what
 * would run code or point git elsewhere once git outside the box reads it, and what isn't the
 * job's. Denied: C itself, `objects/` and `objects/info/` and `worktrees/` themselves (a folder
 * made elsewhere and moved into one of those places would carry what the rules below refuse); C's
 * `config` and `config.worktree` (settings that run programs), `commondir` (which would point git
 * at another git folder), `hooks/`, `info/` (the shared ignore list and attributes) and `modules/`
 * (the checkout's submodules' git folders, each with its own settings and hooks);
 * `objects/info/alternates` and `http-alternates` (other places to read objects from); the user's
 * checkout's own `HEAD` and `index` (its branch and staged work); each worktree's folder itself and
 * the files naming where it and C are, and its `locked`, which would keep `git worktree prune` from
 * ever clearing the side copy away; every other worktree's `HEAD`, `index` and `modules/` (the
 * user's other checkouts, other jobs' side copies); the loose ref of each branch one of them has
 * checked out (`held`), so git can't make, replace or remove it, and `refs`, `refs/heads` and each
 * folder from there down to it, since the sandbox checks a renamed folder's own path, not those of
 * what it holds, so moving one aside, or a folder made elsewhere into its place, would drop or move
 * the branch; and `packed-refs`, so git can't drop or edit a held branch that is only packed. Its
 * lock stays makeable, since every ref deletion takes it (a stash dropped, a cherry-pick's state
 * cleared); renaming or linking anything onto `packed-refs` fails, so deleting a branch or tag git
 * has packed and `git pack-refs` fail, and `git gc` packs no ref. `shallow` and its lock are
 * denied, so a fetch that changes the project's depth fails, as on Linux, and a full project never
 * turns shallow under the user; a plain fetch takes neither. Nor is the lock of the user's
 * checkout's or another worktree's `index` made, or of C's `config`, which the job's git never
 * takes: one left would keep the user's git from staging or changing settings, and git holds
 * `index.lock` through the editor in `git commit -a`. A ref's, a reflog's or the commit-graph's
 * lock stays makeable, as a stash drop and `commit-graph write` take them, and the app removes
 * those a turn left once nothing works in the project (`clearLocksLeft`). No
 * link is made anywhere in C: git outside the box appends a reflog through one, so a link to a file
 * of the user's would write it (the app also clears any after each turn, `clearLinks`). The user's
 * checkout is written by nothing. Denied first whatever an earlier rule allowed (a project in a
 * cache folder), since the last rule that matches wins. git's writes in each git command a job runs
 * were measured
 * (docs/adr/2026-12-03-a-coding-job-on-the-mac-works-in-a-side-copy-of-a-project-folder.md). */
function projectGitRules({ checkout, common, admin, held }: ProjectGit): string[] {
  const at = (path: string) => quotedPath(join(common, path));
  const inC = (path: string) => `^${escapeRegex(join(common, path))}`;
  const literals = [
    "config",
    "config.worktree",
    "commondir",
    "HEAD",
    "index",
    "index.lock",
    "config.lock",
    "objects",
    "objects/info",
    "objects/info/alternates",
    "objects/info/http-alternates",
    "packed-refs",
    "shallow",
    "shallow.lock",
    "worktrees",
  ];
  const subpaths = ["hooks", "info", "modules"];
  const pointers = `${inC("worktrees")}/[^/]+(/(gitdir|commondir|config\\.worktree|locked))?$`;
  const othersState = `${inC("worktrees")}/[^/]+/(HEAD|index|index\\.lock|modules(/.*)?)$`;
  return [
    `(deny file-write* (subpath ${quotedPath(checkout)}) (subpath ${quotedPath(common)}))`,
    `(allow file-write* (require-all (subpath ${quotedPath(common)}) (require-not (literal ${quotedPath(common)}))))`,
    `(deny file-write* ${literals.map((path) => `(literal ${at(path)})`).join(" ")} ${subpaths.map((path) => `(subpath ${at(path)})`).join(" ")} (regex #"${pointers}"))`,
    `(deny file-write* (require-all (regex #"${othersState}")${admin ? ` (require-not (subpath ${quotedPath(admin)}))` : ""}))`,
    ...(held.length > 0
      ? [
          `(deny file-write* ${[...new Set(held.flatMap(heldPlaces))].map((place) => `(literal ${at(place)})`).join(" ")})`,
        ]
      : []),
    `(deny file-write-create (require-all (vnode-type SYMLINK) (subpath ${quotedPath(common)})))`,
  ];
}

/** A checked-out branch's loose ref and every folder above it up to and including `refs`. */
function heldPlaces(branch: string): string[] {
  const steps = ["refs", "heads", ...branch.split("/")];
  return steps.map((_, at) => join(...steps.slice(0, at + 1)));
}

// Only these of the user's environment reach the box: nothing else they export (keys, tokens, an
// SSH agent).
const SHARED =
  /^(HOME|USER|LOGNAME|SHELL|PATH|TERM|TZ|LANG|LC_[A-Z]+|__CF_USER_TEXT_ENCODING|SSL_CERT_(FILE|DIR)|NODE_EXTRA_CA_CERTS|(HTTPS?|ALL|NO)_PROXY|(https?|all|no)_proxy)$/;
const OPEN_SOURCE_ENV =
  /^(GOOGLE_API_KEY|(PI|OPENAI|ANTHROPIC|GEMINI|GOOGLE|OPENROUTER|DEEPSEEK|GROQ|MISTRAL|XAI|OLLAMA|GOOSE|CLINE|KIMI|OPENCODE|OPENHANDS|LLM|QWEN|DASHSCOPE|HERMES|MOONSHOT)_)/;
const AGENTS_OWN: Record<MacCodingAgent, RegExp | null> = {
  atlas: null,
  pi: OPEN_SOURCE_ENV,
  claude_code: /^(ANTHROPIC|CLAUDE)_/,
  codex: /^(OPENAI|CODEX)_/,
  acp: OPEN_SOURCE_ENV,
};

/** Who the job's commits are by: the user's name and email as their git names them, read outside
 * the box before the job ran. */
export interface Identity {
  name: string;
  email: string;
}

// git in the box reads the job's own settings file as its global one and git outside never does,
// so a setting there that runs a program runs only in the box.
const GIT_SETTINGS = "gitconfig";

/** The environment every command of the job starts with: the user's `SHARED` names and their coding
 * agent's sign-in, and git reading only the job's own settings (`GIT_SETTINGS`), committing as
 * `identity`, never tidying itself up, and asking no one for a password. */
export function boxEnvironment(
  user: Record<string, string | undefined>,
  agent: MacCodingAgent,
  places: { state: string; temp: string; excludes: string },
  identity: Identity | null,
  relayed = false,
): Record<string, string> {
  const own = relayed && agent === "pi" ? null : AGENTS_OWN[agent];
  const kept = Object.entries(user).flatMap(([name, value]): [string, string][] =>
    value !== undefined && (SHARED.test(name) || own?.test(name)) ? [[name, value]] : [],
  );
  const settings = [
    ["core.excludesFile", places.excludes],
    // git's own gc in a Project folder would repack the user's whole git folder unasked.
    ["gc.auto", "0"],
    ["maintenance.auto", "false"],
  ];
  return {
    ...Object.fromEntries(kept),
    ...(identity && {
      GIT_AUTHOR_NAME: identity.name,
      GIT_AUTHOR_EMAIL: identity.email,
      GIT_COMMITTER_NAME: identity.name,
      GIT_COMMITTER_EMAIL: identity.email,
    }),
    GIT_CONFIG_COUNT: String(settings.length),
    ...Object.fromEntries(
      settings.flatMap(([key, value], at) => [
        [`GIT_CONFIG_KEY_${at}`, key],
        [`GIT_CONFIG_VALUE_${at}`, value],
      ]),
    ),
    GIT_CONFIG_GLOBAL: join(places.state, GIT_SETTINGS),
    GIT_CONFIG: join(places.state, GIT_SETTINGS),
    GIT_CONFIG_NOSYSTEM: "1",
    GIT_TERMINAL_PROMPT: "0",
    GCM_INTERACTIVE: "never",
    GH_PROMPT_DISABLED: "1",
    GH_CONFIG_DIR: join(places.state, "gh"),
    // OpenCode tells its model to use $TMPDIR/opencode over /tmp, so one job's is never another's.
    TMPDIR: places.temp,
  };
}

/** The job's temporary folder: `/tmp/atlas-<the first 12 hex of its id>`, or in `temps` when
 * given. Not in the job's folder, whose path is too long: macOS caps a Unix socket's path at 104
 * bytes (Linux at 108), and tools that make one in $TMPDIR (Python's multiprocessing among them)
 * assume a folder as short as macOS's own. */
export function jobTemp(jobId: string, temps = TEMPS): string {
  return join(temps, `atlas-${jobId.replace(/^job-/, "").slice(0, 12)}`);
}

/** The job's temporary folder can't be its own: something else is at its place in the shared
 * /tmp. */
export class TempRefused extends Error {}

/** Makes the job's temporary folder before its coding agent starts, open to the app's user alone,
 * or takes the one an earlier run left; refuses (`TempRefused`) a link, or a folder someone else
 * made or others can open. /tmp is sticky on a Mac and on Linux: once checked, no one else can swap
 * it. */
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

// One regex nesting each step down, so one alternative per folder can pass the 1,024 characters
// sandbox-exec reads in a string.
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
