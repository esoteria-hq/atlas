// A coding job's own repository on this Mac: the Repository cloned with the user's own GitHub
// sign-in, or a new one, on the job's Work branch, started as on the cloud computer
// (atlas/connections/coding_job_github.py, `checkout`).
import { rmSync } from "node:fs";
import { join } from "node:path";
import { REPOSITORY } from "./box";
import { quoted } from "./programs";
import type { Run } from "./push";
import { branchNamed } from "./side-copy";
import type { Kept } from "./turn";
import { computerWordOf } from "../../shared/computer-word";

const COMPUTER = computerWordOf(process.platform);

/** Clones the job's Repository (or makes a new repository) in the job's `folder` and takes the
 * Work branch, keeping in `kept` the commit it starts from and the branch its pull request goes
 * into; why not, else null. A starting ref the Repository hasn't takes the clone away again, so
 * the next turn tries afresh. */
export async function makeRepository(
  run: Run,
  folder: string,
  kept: Kept,
  cloneUrl: (repo: string) => string,
): Promise<string | null> {
  const repository = join(folder, REPOSITORY);
  const made = kept.repo
    ? await run(`git clone --quiet ${quoted(cloneUrl(kept.repo))} ${REPOSITORY}`, folder)
    : await run(`git init --quiet -b main ${REPOSITORY}`, folder);
  if (made.code !== 0) {
    const where = kept.repo ? `clone ${kept.repo} with the user's GitHub sign-in` : "make it";
    return `Atlas couldn't ${where} on this ${COMPUTER}: ${made.output.trim().slice(-500)}`;
  }
  const ref = kept.starting_ref ?? null;
  const from = await startOf(run, repository, ref ?? "HEAD");
  if (ref !== null && from === null) {
    rmSync(repository, { recursive: true, force: true });
    return `${kept.repo} has no branch or commit ${ref}, so nothing started.`;
  }
  kept.start = from?.start ?? null;
  kept.into = ref === null ? null : (from?.into ?? null);
  const at = kept.start ? ` ${kept.start}` : "";
  const branched = await run(
    `git checkout --quiet -b ${quoted(kept.work_branch)}${at}`,
    repository,
  );
  return branched.code === 0
    ? null
    : `Atlas couldn't take the Work branch: ${branched.output.trim()}`;
}

async function startOf(
  run: Run,
  repository: string,
  ref: string,
): Promise<{ start: string; into: string | null } | null> {
  for (const named of [`refs/remotes/origin/${ref.replace(/^refs\/heads\//, "")}`, ref]) {
    const found = await run(
      `git rev-parse --verify --quiet --end-of-options ${quoted(`${named}^{commit}`)}`,
      repository,
    );
    if (found.code === 0) {
      return { start: found.output.trim(), into: await branchNamed(run, repository, named) };
    }
  }
  return null;
}
