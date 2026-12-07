// A coding job on one of the user's Project folders works in a side copy of it: a git worktree on
// its Work branch, the user's checkout and git settings left as they were
// (docs/adr/2026-12-03-a-coding-job-on-the-mac-works-in-a-side-copy-of-a-project-folder.md).
import { existsSync, lstatSync, readFileSync, realpathSync, rmSync, statSync } from "node:fs";
import { lstat, readdir, readFile, realpath, rm } from "node:fs/promises";
import { basename, dirname, join, resolve } from "node:path";
import type { CodingJobOnTheMac, CodingStartParams } from "../../contract/generated";
import { DeviceRefused } from "../device/asks";
import { refStorageOf, remoteOf } from "../project-folders/find";
import type { ProjectGit } from "./box";
import { realLook } from "./look";
import { quoted } from "./programs";
import { pushWorkBranch, type Pushed, type Run, type WorkBranch, withoutSignIns } from "./push";
import { workingIn } from "./working";
import { COMPUTER } from "../computer-word";

/** git on the user's project, outside the box: no hook it holds runs, and no file system monitor
 * starts. */
export const GIT = "git -c core.hooksPath=/dev/null -c core.fsmonitor=false";

/** The Project folder a job works a side copy of, as its record keeps it; each path where it
 * really is. */
export interface SideCopy {
  folder: string;
  name: string;
  /** git's folder the project shares with every worktree of it: where the Work branch is, and
   * where the push takes it from. */
  common: string;
  /** The commit the side copy starts at: the starting ref's, else the project's current one. */
  base: string;
  /** The branch its pull request goes into: the starting ref, when that names a branch. */
  into: string | null;
  /** The side copy's own folder in `common` (`worktrees/<name>`), as git named it once it made the
   * copy, before the job ran; none until then. */
  admin: string | null;
}

export interface SideCopyPorts {
  home: string;
  run: Run;
  /** Whether a real path is off-limits, Atlas's own folders and its coding jobs' among them. */
  offLimits(real: string): boolean;
  /** The folder every coding job's folder is in, which no project may hold. */
  jobs: string;
}

/** The Project folder a start names, checked, and where its side copy starts; null for a start with
 * none. Makes nothing; refuses (`DeviceRefused`, saying why) a folder a job may not work in. */
export async function chooseSideCopy(
  ports: SideCopyPorts,
  params: Pick<CodingStartParams, "folder" | "starting_ref">,
): Promise<SideCopy | null> {
  const asked = params.folder;
  if (!asked) return null;
  const refuse = (why: string) =>
    new DeviceRefused("failed", `${asked} ${why}, so nothing started.`);
  const home = realpathSync(ports.home);
  const folder = realOrNull(resolve(home, asked.replace(/^~\/?/, "")));
  if (folder === null || !statSync(folder).isDirectory()) throw refuse(`isn't on this ${COMPUTER}`);
  const shut = shutTo(ports, home);
  if (shut(folder)) throw refuse("is a folder Atlas never works in");
  if (lstatOrNull(join(folder, ".git")) === null) throw refuse("isn't a git project (no .git)");
  // The box keeps a job off the user's branches by their files in `refs` and `packed-refs`; git
  // 2.45's reftable keeps every ref in shared tables, which a job either writes whole or can't
  // commit at all. Read before git runs: an older git can't read such a project.
  const format = await refStorageOf(folder, shut);
  if (format === null) throw refuse("keeps git settings Atlas can't read");
  if (format !== "files") {
    throw refuse(
      `keeps its branches in git's ${format} format, where Atlas can't keep a coding job from moving the branches the user has checked out`,
    );
  }
  const found = await ports.run(`${GIT} rev-parse --path-format=absolute --git-common-dir`, folder);
  const common = found.code === 0 ? realOrNull(found.output.trim()) : null;
  if (common === null) {
    throw refuse(
      `isn't a project git can read: ${found.output
        .trim()
        .split(/\s*\n\s*/)
        .join(" ")}`,
    );
  }
  if (shut(common)) throw refuse("keeps its git data in a folder Atlas never works in");
  const ref = params.starting_ref ?? "HEAD";
  const based = await ports.run(
    `${GIT} rev-parse --verify --quiet --end-of-options ${quoted(`${ref}^{commit}`)}`,
    folder,
  );
  if (based.code !== 0) {
    throw refuse(params.starting_ref ? `has no branch or commit ${ref}` : "has no commit yet");
  }
  return {
    folder,
    name: basename(folder),
    common,
    base: based.output.trim(),
    into: params.starting_ref ? await branchNamed(ports.run, folder, params.starting_ref) : null,
    admin: null,
  };
}

/** Makes the side copy at `repository` on the branch its job last ended on (`branch.ended`), else
 * its Work branch, made from its base when the project hasn't it, or takes the one an earlier run
 * made, and names its own folder in the project's git folder (`admin`); why not, else null.
 * Running again ends the same: the branch an earlier run made is taken as it is. */
export async function makeSideCopy(
  run: Run,
  copy: SideCopy,
  branch: { ended?: string; work: string },
  repository: string,
): Promise<string | null> {
  if (copy.admin !== null && existsSync(join(repository, ".git"))) return null;
  if (!existsSync(join(repository, ".git"))) {
    const there = async (name: string | undefined) =>
      name !== undefined &&
      (await run(`${GIT} rev-parse --verify --quiet ${quoted(`refs/heads/${name}`)}`, copy.folder))
        .code === 0;
    const on = (await there(branch.ended))
      ? branch.ended
      : (await there(branch.work))
        ? branch.work
        : null;
    const made = await run(
      on
        ? `${GIT} worktree add --quiet --force ${quoted(repository)} ${quoted(on)}`
        : `${GIT} worktree add --quiet -b ${quoted(branch.work)} ${quoted(repository)} ${copy.base}`,
      copy.folder,
    );
    if (made.code !== 0) {
      return `Atlas couldn't make a side copy of the project ${copy.name}: ${made.output.trim().slice(-500)}`;
    }
  }
  const named = await run(`${GIT} rev-parse --path-format=absolute --git-dir`, repository);
  const admin = named.code === 0 ? realOrNull(named.output.trim()) : null;
  if (admin === null || !admin.startsWith(join(copy.common, "worktrees") + "/")) {
    return `Atlas couldn't find the side copy of the project ${copy.name} in its git folder.`;
  }
  copy.admin = admin;
  return null;
}

export function projectGit(copy: SideCopy | undefined): ProjectGit | null {
  if (!copy) return null;
  const { folder, common, admin } = copy;
  return { checkout: folder, common, admin, held: checkedOutElsewhere(common, admin) };
}

/** Removes every link, and every file that is neither a plain file nor a folder (a pipe, a socket),
 * in the project's `refs` and `logs` and the side copy's own folder, following none: git outside
 * a job's box, Atlas's or the user's, appends a reflog through a link, so one a job left there to
 * a file of the user's (a shell's startup file) would write that file, and it would wait forever
 * on a pipe left as a ref. Run with nothing of the job's running, before git outside reads the
 * project after a turn and as Atlas starts again after quitting mid-turn. */
export function clearLinks({ common, admin }: Pick<SideCopy, "common" | "admin">): void {
  const clear = (place: string) => {
    let found;
    try {
      found = lstatSync(place);
    } catch {
      return;
    }
    if (found.isDirectory()) {
      for (const name of realLook.names(place)) clear(join(place, name));
    } else if (!found.isFile()) {
      rmSync(place, { force: true });
    }
  };
  for (const place of [join(common, "refs"), join(common, "logs"), ...(admin ? [admin] : [])]) {
    clear(place);
  }
}

/** How long a lock that appeared during a job's turn stays before Atlas may take it for one the
 * job left, and how long it then watches it for a change, however old it is. */
const LEFT_LOCK_MS = 5_000;
const WATCH_MS = 1_000;

/** A ref named in capitals at the top of a git folder or a worktree's own (`HEAD`, `ORIG_HEAD`). */
const TOP_REF_LOCK = /^[A-Z][A-Z_]*\.lock$/;

/** The locks in the project's git folder now, each place's `Lock.id`: what a job's record keeps as
 * its turn starts (`TurnLocks`). */
export async function gitLocksNow(common: string): Promise<TurnLocks> {
  return Object.fromEntries([...(await gitLocks(common))].map(([place, at]) => [place, at.id]));
}

/** Removes each lock a job's turn left in its project, run once nothing of the job runs: a ref's
 * (`packed-refs.lock`, a branch's or tag's in `refs`, a `HEAD.lock`, as gc's reflog expiry takes
 * every worktree's), a reflog's in `logs` (a stash drop's, a reflog expiry's), `shallow.lock`
 * (a fetch changing its depth), the commit-graph's or `objects/maintenance.lock` (a fetch's
 * maintenance), any of which would keep the user's git from committing, stashing, fetching,
 * packing refs or deleting a branch. A lock among `before` (`gitLocksNow` as the turn started) is
 * the user's git's and stays. One that appeared since is removed once it is `LEFT_LOCK_MS` old and stayed unchanged for `WATCH_MS`,
 * and only while no process works in the project (`workingIn`): git holds a ref lock as long as a
 * hook of the user's runs, so neither age nor an open file tells the user's git at work apart.
 * Whether none the turn left remains, so the caller tries again later when one does. Running again
 * ends the same. */
export async function clearLocksLeft(
  project: Pick<SideCopy, "folder" | "common">,
  before: TurnLocks,
): Promise<boolean> {
  const made = [...(await gitLocks(project.common))].filter(
    ([place, at]) => before[place] !== at.id,
  );
  if (made.length === 0) return true;
  const youngest = Math.max(...made.map(([, at]) => at.mtimeMs));
  const wait = Math.min(LEFT_LOCK_MS, Math.max(WATCH_MS, youngest + LEFT_LOCK_MS - Date.now()));
  await new Promise((done) => setTimeout(done, wait));
  if (await workingIn(await projectPlaces(project))) return false;
  let cleared = true;
  for (const [place, at] of made) {
    const now = await lockAt(place);
    if (now?.id === at.id) await rm(place, { force: true });
    else if (now !== null) cleared = false;
  }
  return cleared;
}

/** Each lock's place in the project's git folder, and its `Lock.id`. */
export type TurnLocks = Record<string, string>;

interface Lock {
  /** The file's inode and when it was last written: another lock at the same place differs. */
  id: string;
  mtimeMs: number;
}

async function gitLocks(common: string): Promise<Map<string, Lock>> {
  const found = new Map<string, Lock>();
  const add = async (place: string) => {
    const lock = await lockAt(place);
    if (lock) found.set(place, lock);
    else if ((await lstat(place).catch(() => null))?.isDirectory()) {
      for (const name of await namesIn(place)) await add(join(place, name));
    }
  };
  const info = join(common, "objects", "info");
  for (const place of [
    join(common, "packed-refs.lock"),
    join(common, "shallow.lock"),
    join(common, "refs"),
    join(common, "logs"),
    join(common, "objects", "maintenance.lock"),
    join(info, "commit-graph.lock"),
    join(info, "commit-graphs", "commit-graph-chain.lock"),
  ]) {
    await add(place);
  }
  const worktrees = join(common, "worktrees");
  const owns = (await namesIn(worktrees)).map((name) => join(worktrees, name));
  for (const folder of [common, ...owns]) {
    for (const name of (await namesIn(folder)).filter((each) => TOP_REF_LOCK.test(each))) {
      await add(join(folder, name));
    }
  }
  for (const own of owns) {
    await add(join(own, "refs"));
    await add(join(own, "logs"));
  }
  return found;
}

/** Where a process at work in the project would be: its checkout, its git folder, and each of its
 * worktrees' checkouts. */
async function projectPlaces({
  folder,
  common,
}: Pick<SideCopy, "folder" | "common">): Promise<string[]> {
  const worktrees = join(common, "worktrees");
  const checkouts = await Promise.all(
    (await namesIn(worktrees)).map(async (name) => {
      const named = (
        await readFile(join(worktrees, name, "gitdir"), "utf8").catch(() => "")
      ).trim();
      return named ? await realpath(dirname(named)).catch(() => null) : null;
    }),
  );
  return [folder, common, ...checkouts.filter((each) => each !== null)];
}

async function lockAt(place: string): Promise<Lock | null> {
  const found = await lstat(place).catch(() => null);
  return found?.isFile() && place.endsWith(".lock")
    ? { id: `${found.ino}:${found.mtimeMs}`, mtimeMs: found.mtimeMs }
    : null;
}

async function namesIn(folder: string): Promise<string[]> {
  return readdir(folder).catch(() => []);
}

/** The branches checked out now in every worktree of the project but the side copy (`admin`):
 * the user's checkout's, named in the git folder's own HEAD, and each other worktree's. */
function checkedOutElsewhere(common: string, admin: string | null): string[] {
  const worktrees = join(common, "worktrees");
  const others = realLook
    .names(worktrees)
    .map((name) => join(worktrees, name))
    .filter((place) => realOrNull(place) !== admin);
  const branches = [common, ...others].flatMap((place) => {
    const head = readOrNull(join(place, "HEAD"));
    const branch = head && /^ref: refs\/heads\/(\S+)$/m.exec(head)?.[1];
    return branch && !branch.split("/").some((step) => step === ".." || step === ".")
      ? [branch]
      : [];
  });
  return [...new Set(branches)];
}

function readOrNull(file: string): string | null {
  try {
    return readFileSync(file, "utf8");
  } catch {
    return null;
  }
}

/** Whether the project's origin is on GitHub, where its job's end opens a pull request. */
export async function onGitHub(run: Run, copy: SideCopy): Promise<boolean> {
  const origin = await run(`${GIT} config --get remote.origin.url`, copy.folder);
  return origin.code === 0 && remoteOf(origin.output.trim()).kind === "github";
}

/** Pushes the branch the side copy ended on (`pushWorkBranch`) from the project's own git folder to
 * `origin`, opening its pull request on GitHub, and counts the user's own commits it took there
 * first (`usersUnpushed`). */
export async function publishSideCopy(
  run: Run,
  copies: string,
  copy: SideCopy,
  work: Omit<WorkBranch, "repository" | "to">,
  summary: string,
): Promise<Pushed & Required<Pick<CodingJobOnTheMac, "pushed_users_commits">>> {
  const inProject = `${work.branch} is in the project on this ${COMPUTER}.`;
  const origin = await run(`${GIT} config --get remote.origin.url`, copy.folder);
  if (origin.code !== 0 || !origin.output.trim()) {
    return {
      pr_url: null,
      not_pushed: `The project ${copy.name} has no remote, so nothing was pushed: ${inProject}`,
      pushed: null,
      pushed_users_commits: 0,
    };
  }
  const address = await run(`${GIT} remote get-url --push origin`, copy.folder);
  const where = remoteOf(origin.output.trim());
  const pr = where.kind === "github" ? { repo: where.repo, into: copy.into } : null;
  const users = await usersUnpushed(run, copy, work);
  const pushed = await pushWorkBranch(
    run,
    copies,
    { ...work, repository: copy.common, to: { url: address.output.trim(), pr } },
    summary,
  );
  if (pushed.pushed !== null) {
    // Pushed from a copy by its address, so the project's own git learns of it only here.
    await run(
      `${GIT} --git-dir=${quoted(copy.common)} update-ref ${quoted(`refs/remotes/origin/${work.branch}`)} ${quoted(pushed.pushed)}`,
      copy.folder,
    );
  }
  const counted = { ...pushed, pushed_users_commits: pushed.pushed === null ? 0 : users };
  if (pushed.not_pushed !== null)
    return { ...counted, not_pushed: `${pushed.not_pushed} ${inProject}` };
  if (pr !== null) return counted;
  const host = hostOf(origin.output.trim());
  return {
    ...counted,
    not_pushed: `Atlas pushed ${work.branch} to the project's origin${host ? ` (${host})` : ""}, as it does at every job's end, but opened no pull request: Atlas opens pull requests only on GitHub. The branch is in the project ${copy.name} on this ${COMPUTER} too.`,
  };
}

// `refs/remotes/origin/*` is the user's git's own word for what the origin has, as `git status`
// counts "ahead"; asking the origin would need its whole history fetched.
async function usersUnpushed(
  run: Run,
  copy: SideCopy,
  work: Pick<WorkBranch, "start" | "branch" | "lastPushed">,
): Promise<number> {
  if (work.lastPushed !== null || work.start === null) return 0;
  const git = `${GIT} --git-dir=${quoted(copy.common)}`;
  const met = await run(
    `${git} merge-base ${quoted(work.start)} ${quoted(`refs/heads/${work.branch}`)}`,
    copy.folder,
  );
  if (met.code !== 0) return 0;
  const counted = await run(
    `${git} rev-list --count ${quoted(met.output.trim())} --not --remotes=origin`,
    copy.folder,
  );
  const count = Number.parseInt(counted.output.trim(), 10);
  return counted.code === 0 && Number.isFinite(count) ? count : 0;
}

function shutTo(ports: SideCopyPorts, home: string): (real: string) => boolean {
  const jobs = realOrNull(ports.jobs) ?? ports.jobs;
  return (real) =>
    ports.offLimits(real) || !real.startsWith(`${home}/`) || `${jobs}/`.startsWith(`${real}/`);
}

/** The branch `ref` names in the project or a clone, as a pull request goes into it; none for a
 * tag or a commit. `ref` never starts with a dash (the contract's `StartingRef`): rev-parse prints
 * the `--end-of-options` other commands take. */
export async function branchNamed(run: Run, folder: string, ref: string): Promise<string | null> {
  const named = await run(`${GIT} rev-parse --symbolic-full-name ${quoted(ref)}`, folder);
  const full = named.code === 0 ? named.output.trim() : "";
  return /^refs\/(?:heads|remotes\/origin)\/(.+)$/.exec(full)?.[1] ?? null;
}

function hostOf(url: string): string | null {
  const found =
    /^[a-z][a-z0-9+.-]*:\/\/([^/:?#]+)/i.exec(withoutSignIns(url)) ??
    /^(?:[^@/]+@)?([^/:]+):/.exec(url);
  const host = found?.[1];
  return host && host !== "file" ? host : null;
}

function realOrNull(path: string): string | null {
  try {
    return realpathSync(path);
  } catch {
    return null;
  }
}

function lstatOrNull(path: string) {
  try {
    return lstatSync(path);
  } catch {
    return null;
  }
}
