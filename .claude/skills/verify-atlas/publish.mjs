// `publish <file>…`: a run's pictures and videos into this repo, so a PR can show them, and the
// markdown that shows them. Each publish is one commit with no parent, kept by a ref of its own
// under refs/evidence/ (docs/adr/2026-11-18-pr-pictures-live-under-hidden-refs-in-this-repo.md):
// GitHub serves its files at /raw/<commit>/ to whoever can read the repo, a plain `git fetch`
// never downloads them, and two agents publishing at once never touch the same ref. Where GitHub's
// API is refused (a Claude Code cloud session), or with `--upload`, the same commit is built with
// git alone and pushed to a branch `evidence-upload/<name>`, which CI moves to refs/evidence/<name>
// (docs/adr/2026-11-19-a-cloud-session-uploads-pr-pictures-through-a-transient-branch.md).
import { spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { existsSync, mkdtempSync, readFileSync, realpathSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { extname, join, relative, resolve } from "node:path";

export const PICTURES = new Set([".png", ".jpg", ".jpeg", ".gif"]);
export const VIDEOS = new Set([".mp4", ".webm"]);
// GitHub's API takes a file up to 100 MB; a PR's video needs nothing near it.
export const MAX_BYTES = 50 * 1024 * 1024;
// The id `up` gives a run, the one scripts/check_pr_evidence.py counts.
const RUN_ID = /^\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2}-\d+$/;
// The name an upload's commit carries: its pictures are a run's, not a person's work.
const UPLOADER = {
  GIT_AUTHOR_NAME: "verify-atlas",
  GIT_AUTHOR_EMAIL: "verify-atlas@users.noreply.github.com",
  GIT_COMMITTER_NAME: "verify-atlas",
  GIT_COMMITTER_EMAIL: "verify-atlas@users.noreply.github.com",
};

/** Where a run's evidence file goes in the commit: `<run id>/<path inside evidence/>`, from a
 * path under `.verify/<run>/evidence/` or `.verify/linux/<run>/evidence/`; null for anything else. */
export function placeOf(path) {
  const match = /(?:^|\/)\.verify\/(?:linux\/)?([^/]+)\/evidence\/(.+)$/.exec(path);
  return match ? `${match[1]}/${match[2]}` : null;
}

/** The markdown line that shows one published file: a picture inline (a GIF plays), a video as
 * a link, since GitHub plays only videos uploaded through its own page. */
export function markdownFor(repo, commit, place) {
  const url = `https://github.com/${repo}/raw/${commit}/${place}`;
  return VIDEOS.has(extname(place).toLowerCase())
    ? `[${place} (video)](${url})`
    : `![${place}](${url})`;
}

function gh(args, input) {
  const done = spawnSync("gh", args, { input, encoding: "utf8", maxBuffer: 1 << 26 });
  if (done.error) throw new Error(`publish needs GitHub's gh, signed in: ${done.error.message}`);
  if (done.status !== 0) throw new Error(`gh ${args.slice(0, 3).join(" ")}: ${done.stderr.trim()}`);
  return done.stdout.trim();
}

const post = (repo, what, body) =>
  gh(["api", "--method", "POST", `repos/${repo}/git/${what}`, "--input", "-", "--jq", ".sha"],
    JSON.stringify(body));

/** Publishes `paths` (each a run's evidence) and returns one markdown line per file: through
 * GitHub's API, or through an `evidence-upload/` branch when `upload` is set or the API refuses. */
export function publish(paths, { fail, root, upload = false }) {
  if (!paths.length) fail("publish needs the evidence files, e.g. .verify/<run>/evidence/home/after.png");
  const files = [...new Set(paths.map((path) => resolve(path)))].map((path) => {
    if (!existsSync(path)) fail(`${path} doesn't exist`);
    // Where a link leads, so a link in a run's evidence never uploads a file from elsewhere.
    const full = realpathSync(path);
    const place = placeOf(relative(realpathSync(root), full));
    const kind = extname(full).toLowerCase();
    if (!place) fail(`${path} isn't a run's evidence (.verify/<run>/evidence/…)`);
    if (!RUN_ID.test(place.split("/")[0]))
      fail(`${path} isn't from a verify-atlas run: its folder isn't a run id like 2026-11-18-09-30-00-4242`);
    if (!PICTURES.has(kind) && !VIDEOS.has(kind))
      fail(`${path} isn't a picture or a video (${[...PICTURES, ...VIDEOS].join(" ")})`);
    if (statSync(full).size > MAX_BYTES) fail(`${path} is over 50 MB: record a shorter stretch`);
    return { full, place };
  });
  const runs = [...new Set(files.map(({ place }) => place.split("/")[0]))];
  const name = `${runs[0]}-${randomBytes(3).toString("hex")}`;
  const message = `verify-atlas evidence: ${runs.join(" ")}`;
  try {
    if (!upload) {
      try {
        return throughApi(files, name, message);
      } catch (error) {
        console.error(`atlas-verify: GitHub's API refused (${error.message}); uploading through a branch`);
      }
    }
    return throughBranch(files, name, message, root);
  } catch (error) {
    fail(error.message);
  }
}

function throughApi(files, name, message) {
  const repo = gh(["repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"]);
  const tree = files.map(({ full, place }) => ({
    path: place,
    mode: "100644",
    type: "blob",
    sha: post(repo, "blobs", { content: readFileSync(full).toString("base64"), encoding: "base64" }),
  }));
  const commit = post(repo, "commits", { message, tree: post(repo, "trees", { tree }), parents: [] });
  gh(["api", "--method", "POST", `repos/${repo}/git/refs`, "--input", "-", "--jq", ".ref"],
    JSON.stringify({ ref: `refs/evidence/${name}`, sha: commit }));
  return files.map(({ place }) => markdownFor(repo, commit, place));
}

/** The same commit built in an index of its own, so the user's index and files stay as they
 * were, and pushed to `evidence-upload/<name>`, the one kind of ref a cloud session may push. */
function throughBranch(files, name, message, root) {
  const scratch = mkdtempSync(join(tmpdir(), "verify-upload-"));
  const env = { ...process.env, ...UPLOADER, GIT_INDEX_FILE: join(scratch, "index") };
  const git = (...args) => {
    const done = spawnSync("git", ["-C", root, ...args], { env, encoding: "utf8" });
    if (done.error) throw new Error(`publish needs git: ${done.error.message}`);
    if (done.status !== 0) throw new Error(`git ${args[0]}: ${done.stderr.trim()}`);
    return done.stdout.trim();
  };
  try {
    const url = git("remote", "get-url", "origin");
    const repo = /github\.com[:/]([^/]+\/[^/]+?)(?:\.git)?\/?$/.exec(url)?.[1];
    if (!repo) throw new Error(`origin (${url}) isn't a GitHub repo`);
    for (const { full, place } of files)
      git("update-index", "--add", "--cacheinfo", `100644,${git("hash-object", "-w", full)},${place}`);
    const commit = git("commit-tree", "--no-gpg-sign", "-m", message, git("write-tree"));
    // Pictures alone: the pre-push hook checks a branch's code, and this branch holds none.
    git("push", "--no-verify", "--quiet", "origin", `${commit}:refs/heads/evidence-upload/${name}`);
    return files.map(({ place }) => markdownFor(repo, commit, place));
  } finally {
    rmSync(scratch, { recursive: true, force: true });
  }
}
