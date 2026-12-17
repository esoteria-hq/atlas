// Interactive and inspection coding job handlers on this computer (`coding.dump`, `.transcript`,
// `.diff`, `.open_folder`, `.pull_request`, `.check`, `.files`, `.permission_reply`,
// `.git_action`).
import { spawn } from "node:child_process";
import {
  copyFileSync,
  existsSync,
  lstatSync,
  readdirSync,
  realpathSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { join, resolve, sep } from "node:path";
import type {
  CodingChangesOnTheMac,
  CodingCommit,
  CodingFilesParams,
  CodingFilesResult,
  CodingGitActionParams,
  CodingGitActionResult,
  CodingJobOnTheMac,
  CodingPermissionReplyParams,
  CodingPermissionReplyResult,
  CodingProgressOnTheMac,
  CodingTranscriptEntry,
} from "../../contract/generated";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import {
  acpRequestKey,
  findPendingPermissionEvent,
  pendingPermissionOf,
  permissionReplyLine,
} from "./acp-program";
import { endedOn } from "./ended-on";
import { saidSince } from "./own-agent-turns";
import { jsonLines, PROGRAMS, quoted } from "./programs";
import { diffIn, type GitRead, transcriptDiffIn } from "./progress";
import { readPullRequest } from "./pull-request";
import type { Run } from "./push";
import { GIT } from "./side-copy";
import { fromRepository, newest, openCodeEntries } from "./transcript";
import { type Kept, type Live, readText, type TurnPorts } from "./turn";
import { checkCommands, foundBy } from "./user-tools";

const MAX_LISTED_FILES = 200;
const SUPPORTED_EDITORS: readonly string[] = ["cursor", "code", "zed"];
const WALK_SKIP = new Set([
  ".git",
  "node_modules",
  ".next",
  "dist",
  "build",
  "__pycache__",
  ".venv",
  "target",
]);
const WALK_MAX_DEPTH = 8;
const WALK_MAX_VISITED = 5_000;

interface DirectActionPorts {
  home: string;
  pushes: string;
  env: Record<string, string | undefined>;
  run: Run;
  offLimits(real: string): boolean;
  shown(path: string): string;
  found(jobId: string): Kept;
  liveOf(jobId: string): Live | undefined;
  folderOf(jobId: string): string;
  repositoryOf(kept: Kept): string;
  keep(kept: Kept): void;
  keepMessages(jobId: string, messages: Record<string, unknown>[]): void;
  readerOf(kept: Kept): GitRead;
  commitsOf(kept: Kept, branch: string): Promise<CodingCommit[]>;
  publish(
    kept: Kept,
    branch: string,
    commits: CodingCommit[],
    summary: string,
  ): Promise<Pick<CodingJobOnTheMac, "pr_url" | "not_pushed" | "pushed_users_commits">>;
  changesOf(kept: Kept): Promise<CodingChangesOnTheMac | null>;
  turns: TurnPorts;
  progress?: ((progress: CodingProgressOnTheMac) => void) | undefined;
  openFolder?: ((folder: string) => Promise<boolean>) | undefined;
}

/** Builds the device-line handlers for inspection and interactive coding actions. */
export function directActionHandlers(
  ports: DirectActionPorts,
): Pick<
  DeviceHandlers,
  | "coding.dump"
  | "coding.transcript"
  | "coding.pull_request"
  | "coding.check"
  | "coding.diff"
  | "coding.open_folder"
  | "coding.files"
  | "coding.permission_reply"
  | "coding.git_action"
> {
  return {
    "coding.dump": async ({ job_id }) => {
      ports.found(job_id);
      const folder = ports.folderOf(job_id);
      const transcript = join(folder, "transcript.jsonl");
      const events = join(folder, "events.jsonl");
      const served = ports.liveOf(job_id)?.served;
      if (served) {
        ports.keepMessages(job_id, await served.server.messages(served.session).catch(() => []));
      }
      if (existsSync(events)) copyFileSync(events, transcript);
      else writeFileSync(transcript, "");
      return { path: ports.shown(transcript), bytes: statSync(transcript).size };
    },
    "coding.transcript": async ({ job_id }) => {
      const kept = ports.found(job_id);
      const repo = ports.repositoryOf(kept);
      const events = jsonLines(readText(join(ports.folderOf(job_id), "events.jsonl")));
      const diff = await transcriptDiffIn(ports.readerOf(kept), repo, kept.start).catch(() => null);
      const format = (entries: CodingTranscriptEntry[]) => ({
        job_id,
        ...newest(fromRepository(entries, repo)),
        ...(diff ? { diff } : {}),
      });
      if (kept.agent !== "atlas") return format(PROGRAMS[kept.agent].entries(events));
      const served = ports.liveOf(job_id)?.served;
      const messages = served
        ? await served.server.messages(served.session).catch(() => events)
        : events;
      return format(openCodeEntries(messages));
    },
    "coding.pull_request": async ({ job_id }) =>
      readPullRequest(ports.run, job_id, ports.found(job_id).pr_url, ports.pushes),
    "coding.check": async ({ commands }) => ({
      installed: await checkCommands(ports.run, ports.home, commands ?? []),
    }),
    "coding.diff": async ({ job_id }) => {
      const kept = ports.found(job_id);
      const diff = await diffIn(ports.readerOf(kept), ports.repositoryOf(kept), kept.start);
      return { job_id, ...diff };
    },
    "coding.open_folder": async ({ job_id }) => {
      const kept = ports.found(job_id);
      const repoFolder = ports.repositoryOf(kept);
      if (!existsSync(repoFolder) || !ports.openFolder) return { job_id, opened: false };
      return { job_id, opened: await ports.openFolder(repoFolder) };
    },
    "coding.files": (params) => handleFiles(ports, params),
    "coding.permission_reply": (params) => handlePermissionReply(ports, params),
    "coding.git_action": (params) => handleGitAction(ports, params),
  };
}

async function handleFiles(
  ports: DirectActionPorts,
  { folder, job_id, query, limit }: CodingFilesParams,
): Promise<CodingFilesResult> {
  const maxFiles = Math.max(1, Math.min(MAX_LISTED_FILES, Math.floor(limit ?? 100)));
  const needle = (query ?? "").trim().toLowerCase();
  if (job_id) {
    const kept = ports.found(job_id);
    const repoFolder = ports.repositoryOf(kept);
    if (!existsSync(repoFolder)) return { files: [] };
    const files = await listJobFiles(
      ports.readerOf(kept),
      repoFolder,
      ports.offLimits,
      needle,
      maxFiles,
    );
    return { files };
  }
  if (!folder) return { files: [] };
  const homeReal = realpathSync(ports.home);
  const candidate = resolve(homeReal, folder.replace(/^~\/?/, ""));
  let targetDir: string;
  try {
    targetDir = realpathSync(candidate);
  } catch {
    return { files: [] };
  }
  if (
    ports.offLimits(targetDir) ||
    (targetDir !== homeReal && !targetDir.startsWith(`${homeReal}${sep}`))
  ) {
    throw new DeviceRefused("failed", `${folder} is a folder Atlas never works in.`);
  }
  if (!statSync(targetDir).isDirectory()) return { files: [] };
  const files = await listFolderFiles(ports.run, targetDir, ports.offLimits, needle, maxFiles);
  return { files };
}

async function handlePermissionReply(
  ports: DirectActionPorts,
  { job_id, request_id, decision, option_id }: CodingPermissionReplyParams,
): Promise<CodingPermissionReplyResult> {
  const kept = ports.found(job_id);
  const state = ports.liveOf(job_id);
  if (!state || !state.session || kept.agent !== "acp") {
    return { job_id, accepted: false };
  }
  const said = saidSince(ports.turns, kept, state.session.from);
  const matched = findPendingPermissionEvent(said, state.session.answered, request_id);
  if (!matched) return { job_id, accepted: false };
  const chosenOptionId =
    option_id?.trim() ||
    (decision === "deny"
      ? null
      : (matched.options.find((opt) => opt.kind === decision)?.id ??
        matched.options.find((opt) => opt.kind === "allow_once" || opt.kind === "allow_always")
          ?.id ??
        null));
  const rawId =
    typeof matched.rawId === "number" || typeof matched.rawId === "string"
      ? matched.rawId
      : request_id;
  const reply = permissionReplyLine(rawId, decision, chosenOptionId);
  state.session.answered.add(acpRequestKey(matched.rawId));
  state.session.answered.add(JSON.stringify(matched.rawId));
  state.session.write([reply]);
  const nextPending = pendingPermissionOf(said, state.session.answered);
  state.pendingPermission = nextPending;
  if (ports.progress) {
    const repo = ports.repositoryOf(kept);
    const { entries, cut } = newest(fromRepository(PROGRAMS.acp.entries(said), repo));
    ports.progress({
      job_id,
      entries,
      cut,
      changes: await ports.changesOf(kept).catch(() => null),
      pending_permission: nextPending,
    });
  }
  return { job_id, accepted: true };
}

async function handleGitAction(
  ports: DirectActionPorts,
  { job_id, action, message, editor }: CodingGitActionParams,
): Promise<CodingGitActionResult> {
  const kept = ports.found(job_id);
  const repoFolder = ports.repositoryOf(kept);
  if (action === "commit") return commitRepo(ports, kept, repoFolder, message);
  if (action === "push_pr") return pushPullRequest(ports, kept);
  return openInEditor(ports, job_id, repoFolder, editor);
}

async function commitRepo(
  ports: DirectActionPorts,
  kept: Kept,
  repoFolder: string,
  message: string | null | undefined,
): Promise<CodingGitActionResult> {
  const job_id = kept.job_id;
  if (!existsSync(join(repoFolder, ".git"))) {
    return { job_id, ok: false, detail: "Repository not found." };
  }
  const commitMessage = (message ?? "").trim() || kept.title || "Atlas coding changes";
  const read = ports.readerOf(kept);
  const staged = await read("add -A");
  if (staged.code !== 0) {
    return { job_id, ok: false, detail: staged.output.trim() || "git add failed." };
  }
  const clean = await read("diff --cached --quiet");
  if (clean.code === 0) {
    return { job_id, ok: false, detail: "Nothing to commit." };
  }
  const committed = await read(`commit -m ${quoted(commitMessage)}`);
  if (committed.code !== 0) {
    return { job_id, ok: false, detail: committed.output.trim() || "git commit failed." };
  }
  kept.branch = await endedOn(ports.run, kept, ports.folderOf(job_id));
  ports.keep(kept);
  return {
    job_id,
    ok: true,
    detail: committed.output.trim().split("\n")[0] || "Committed changes.",
  };
}

async function pushPullRequest(
  ports: DirectActionPorts,
  kept: Kept,
): Promise<CodingGitActionResult> {
  const job_id = kept.job_id;
  if (!kept.repo && !kept.project) {
    return {
      job_id,
      ok: false,
      detail: "This job has no remote repository to push to.",
      pr_url: null,
    };
  }
  const branch = kept.branch ?? (await endedOn(ports.run, kept, ports.folderOf(job_id)));
  const commits = await ports.commitsOf(kept, branch);
  const published = await ports.publish(kept, branch, commits, kept.end?.summary || kept.title);
  ports.keep(kept);
  if (published.pr_url) {
    return {
      job_id,
      ok: true,
      detail: `Opened pull request: ${published.pr_url}`,
      pr_url: published.pr_url,
    };
  }
  if (published.not_pushed) {
    const pushed = published.not_pushed.startsWith("Atlas pushed ");
    return {
      job_id,
      ok: pushed,
      detail: published.not_pushed,
      pr_url: kept.pr_url ?? null,
    };
  }
  return {
    job_id,
    ok: true,
    detail: `Pushed ${branch}.`,
    pr_url: kept.pr_url ?? null,
  };
}

async function openInEditor(
  ports: DirectActionPorts,
  job_id: string,
  repoFolder: string,
  editor: string | null | undefined,
): Promise<CodingGitActionResult> {
  if (!existsSync(repoFolder)) {
    return { job_id, ok: false, detail: "Repository folder does not exist." };
  }
  const preferred =
    editor && SUPPORTED_EDITORS.includes(editor)
      ? [editor, ...SUPPORTED_EDITORS.filter((each) => each !== editor)]
      : [...SUPPORTED_EDITORS];
  for (const candidate of preferred) {
    const bin = await foundBy(ports.run, ports.home, candidate);
    if (!bin) continue;
    const child = spawn(bin, [repoFolder], {
      cwd: repoFolder,
      env: ports.env,
      detached: true,
      stdio: "ignore",
      windowsHide: true,
    });
    child.on("error", () => undefined);
    child.unref();
    return { job_id, ok: true, detail: `Opened in ${candidate}.` };
  }
  if (ports.openFolder && (await ports.openFolder(repoFolder))) {
    return { job_id, ok: true, detail: "Opened folder in file manager." };
  }
  return { job_id, ok: false, detail: "No supported editor found." };
}

async function listJobFiles(
  read: GitRead,
  repoFolder: string,
  offLimits: (real: string) => boolean,
  needle: string,
  limit: number,
): Promise<string[]> {
  if (existsSync(join(repoFolder, ".git"))) {
    const listed = await read(
      "-c core.hooksPath=/dev/null -c core.fsmonitor=false ls-files --cached --others --exclude-standard",
    );
    if (listed.code === 0) return filterFiles(listed.output.split("\n"), needle, limit);
  }
  return walkBoundedFiles(repoFolder, offLimits, needle, limit);
}

async function listFolderFiles(
  run: Run,
  folder: string,
  offLimits: (real: string) => boolean,
  needle: string,
  limit: number,
): Promise<string[]> {
  if (existsSync(join(folder, ".git"))) {
    const listed = await run(`${GIT} ls-files --cached --others --exclude-standard`, folder);
    if (listed.code === 0) return filterFiles(listed.output.split("\n"), needle, limit);
  }
  return walkBoundedFiles(folder, offLimits, needle, limit);
}

function filterFiles(raw: readonly string[], needle: string, limit: number): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const line of raw) {
    const trimmed = line.trim();
    if (!trimmed || seen.has(trimmed)) continue;
    if (needle && !trimmed.toLowerCase().includes(needle)) continue;
    seen.add(trimmed);
    out.push(trimmed);
    if (out.length >= limit) break;
  }
  return out;
}

function walkBoundedFiles(
  root: string,
  offLimits: (real: string) => boolean,
  needle: string,
  limit: number,
): string[] {
  const out: string[] = [];
  let visited = 0;
  const walk = (dir: string, relPrefix: string, depth: number) => {
    if (depth > WALK_MAX_DEPTH || visited >= WALK_MAX_VISITED || out.length >= limit) return;
    let names: string[];
    try {
      names = readdirSync(dir).sort();
    } catch {
      return;
    }
    for (const name of names) {
      if (visited >= WALK_MAX_VISITED || out.length >= limit) break;
      if (WALK_SKIP.has(name)) continue;
      visited += 1;
      const full = join(dir, name);
      let stat;
      try {
        stat = lstatSync(full);
      } catch {
        continue;
      }
      if (stat.isSymbolicLink() || offLimits(full)) continue;
      const rel = relPrefix ? `${relPrefix}/${name}` : name;
      if (stat.isDirectory()) {
        walk(full, rel, depth + 1);
      } else if (stat.isFile()) {
        if (!needle || rel.toLowerCase().includes(needle)) out.push(rel);
      }
    }
  };
  walk(root, "", 0);
  return out;
}
