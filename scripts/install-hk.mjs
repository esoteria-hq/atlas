// Installs the one hk the repo pins, which runs its git hooks (hk.pkl), checked against its SHA-256.
//
//   node scripts/install-hk.mjs [dir]     puts hk in dir, ~/.hk/bin by default, and prints its path
//   node scripts/install-hk.mjs --path    prints where the hooks find it, installed or not
//   node scripts/install-hk.mjs --version prints the pinned version
//
// The sync-main skill runs it; .githooks/* call hk by that path, so a git client started without
// the shell's PATH still finds it.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { chmodSync, copyFileSync, existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { homedir, tmpdir } from "node:os";
import { join } from "node:path";

export const VERSION = "2.13.0";

// Each platform's build at VERSION and its SHA-256, as hk's signed release manifest
// (packslip.sigstore.json) lists it. hk publishes no Intel Mac build.
const BUILDS = {
  "darwin-arm64": ["hk-aarch64-apple-darwin.tar.gz", "64efc441dc0858a175909fd6253ddd6c540da80e7d1bd2a2ad0ec9c0cdab3d97"],
  "linux-x64": ["hk-x86_64-unknown-linux-musl.tar.gz", "3d5ae62e2befe95fa6fc7ffd63a0876c3efe3409634fbd6561b8bb0be787eeae"],
  "linux-arm64": ["hk-aarch64-unknown-linux-musl.tar.gz", "cff2d433a82104ace7084a23970ff05b0bf3ca529e00c61da20780104106a3dd"],
};

const DEFAULT_DIR = join(homedir(), ".hk", "bin");

function installed(hk) {
  try {
    return execFileSync(hk, ["--version"], { encoding: "utf8" }).trim();
  } catch {
    return null;
  }
}

async function install(dir) {
  const platform = `${process.platform}-${process.arch}`;
  const found = BUILDS[platform];
  if (!found) throw new Error(`No pinned hk for ${platform}.`);
  const [name, sha256] = found;
  const hk = join(dir, "hk");
  if (existsSync(hk) && installed(hk) === `hk ${VERSION}`) return hk;

  const url = `https://github.com/jdx/hk/releases/download/v${VERSION}/${name}`;
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url}: ${response.status}`);
  const tarball = Buffer.from(await response.arrayBuffer());
  const got = createHash("sha256").update(tarball).digest("hex");
  if (got !== sha256) throw new Error(`${url} isn't the pinned build: ${got}`);

  const scratch = mkdtempSync(join(tmpdir(), "atlas-hk-"));
  try {
    writeFileSync(join(scratch, "hk.tgz"), tarball);
    execFileSync("tar", ["-xzf", "hk.tgz", "hk"], { cwd: scratch });
    mkdirSync(dir, { recursive: true });
    copyFileSync(join(scratch, "hk"), hk);
    chmodSync(hk, 0o755);
  } finally {
    rmSync(scratch, { recursive: true, force: true });
  }
  const version = installed(hk);
  if (version !== `hk ${VERSION}`) throw new Error(`${hk} reports ${version}, not hk ${VERSION}.`);
  return hk;
}

if (process.argv[2] === "--version") console.log(VERSION);
else if (process.argv[2] === "--path") console.log(join(DEFAULT_DIR, "hk"));
else console.log(await install(process.argv[2] ?? DEFAULT_DIR));
