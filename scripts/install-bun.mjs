// Installs the one Bun the repo pins, the desktop's installer and script runner, checked against its npm integrity.
//
//   node scripts/install-bun.mjs [dir]   puts bun (bun.exe on Windows) in dir, ~/.bun/bin by default
//   node scripts/install-bun.mjs <dir> --verify-cache   checks the Linux x64 executable before reuse
//   node scripts/install-bun.mjs --version   prints the pinned version, as desktop/package.json's
//                                            packageManager names it
//
// CI runs it through .github/actions/desktop-packages, the Linux verify container through
// infra/verify-linux/verify.
// It fetches the platform's package from npm rather than through oven-sh/setup-bun: setup-bun
// downloads from Bun's GitHub releases, where a canary is one tag that moves with every build, so
// it can't hold a canary still; npm keeps each canary under its own version and checksum.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { chmodSync, createReadStream, existsSync, mkdirSync, mkdtempSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

// A canary, npm's name for Bun 1.4.6-canary.1: `bun lint`, which the desktop's lint moves to
// next, exists only in it, so one binary installs, runs the scripts and lints
// (docs/adr/2026-11-21-the-desktop-installs-and-runs-its-scripts-with-bun.md). Move to the first
// stable release that has `bun lint`.
export const VERSION = "1.4.5-canary.20261121.1";
const REVISION = "1.4.6-canary.1+b15f51302";

// Each platform's package and its npm integrity at VERSION (`dist.integrity` of @oven/<package>).
// The Linux x64 runner cache also pins the extracted executable's SHA-256.
const PACKAGES = {
  "linux-x64": [
    "bun-linux-x64",
    "sha512-T7q+fycJnWH7jFTXjsAKcXp49UXXL/RFROOUVxMjxDqnNeU8MB/uCreHvIENSykFQJp2d6hIeU/08PZNyvSCcg==",
    "c9a41acf4ce59ff09758e5e8d5a8cc6bfd644842869a6576ba82c18117f56df3",
  ],
  "linux-arm64": ["bun-linux-aarch64", "sha512-26VPonDVYBk67i4y+3ZuuA8cWbSUgSd97KZ8JkM5canjnsyRouee1UAW19SLjpVQxxPldbJfFGSk/i1jOtXyiA=="],
  "darwin-arm64": ["bun-darwin-aarch64", "sha512-StCbqP9gmgcfL0BFQT0DN063g5exHvmCl6Cugvz3w18LwcLwNDX6y5o6cDu6ok1fzl1VdDmBjqQuS+UWyoqJNA=="],
  "darwin-x64": ["bun-darwin-x64", "sha512-MpLdZBYSwfUK6266sbKLWxd9Pzw2CJjDaGWbBN8g275CGXHLEZCvZq2H+qjhDfde+XixHJ52HQJQdi0t/D5pCA=="],
  "win32-x64": ["bun-windows-x64", "sha512-HGEjgb5jTGHeucWJqlS+KllLUUbSPJG2fXOxqjhKowUbkQSQV9TKSY+9w0S8vt98LW0G/OwAFv3ho53in8iucQ=="],
  "win32-arm64": ["bun-windows-aarch64", "sha512-unPdRsnI4zZjBgMk5cymWC/1PQnrDFP7olPob/Zi9hoZpjMS4wYYFOaEG0GNgwPMazjrp0b2HO9tJ+FujC+RbA=="],
};

function installed(bun) {
  try {
    return execFileSync(bun, ["--revision"], { encoding: "utf8" }).trim();
  } catch {
    return null;
  }
}

async function executableDigest(file) {
  const hash = createHash("sha256");
  for await (const chunk of createReadStream(file)) hash.update(chunk);
  return hash.digest("hex");
}

async function install(dir, verifyCache) {
  const platform = `${process.platform}-${process.arch}`;
  const found = PACKAGES[platform];
  if (!found) throw new Error(`No pinned Bun for ${platform}.`);
  const [name, integrity, executableSha256] = found;
  if (verifyCache && !executableSha256) throw new Error(`No pinned Bun executable digest for ${platform}.`);
  const exe = process.platform === "win32" ? "bun.exe" : "bun";
  const bun = join(dir, exe);
  if (existsSync(bun)) {
    const matches = verifyCache
      ? await executableDigest(bun) === executableSha256
      : installed(bun) === REVISION;
    if (matches) {
      if (verifyCache) console.error("Reused the verified Bun executable.");
      return bun;
    }
  }

  const url = `https://registry.npmjs.org/@oven/${name}/-/${name}-${VERSION}.tgz`;
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url}: ${response.status}`);
  const tarball = Buffer.from(await response.arrayBuffer());
  const got = `sha512-${createHash("sha512").update(tarball).digest("base64")}`;
  if (got !== integrity) throw new Error(`${url} isn't the pinned build: ${got}`);

  mkdirSync(dir, { recursive: true });
  const scratch = mkdtempSync(join(dir, ".bun-"));
  try {
    writeFileSync(join(scratch, "bun.tgz"), tarball);
    execFileSync("tar", ["-xzf", "bun.tgz", `package/bin/${exe}`], { cwd: scratch });
    const extracted = join(scratch, "package", "bin", exe);
    if (verifyCache && await executableDigest(extracted) !== executableSha256) {
      throw new Error(`${url} doesn't contain the pinned ${exe} executable.`);
    }
    chmodSync(extracted, 0o755);
    const revision = installed(extracted);
    if (revision !== REVISION) throw new Error(`${extracted} reports ${revision}, not ${REVISION}.`);
    renameSync(extracted, bun);
  } finally {
    rmSync(scratch, { recursive: true, force: true });
  }
  if (verifyCache) console.error("Installed the verified Bun executable.");
  return bun;
}

if (process.argv[2] === "--version") console.log(VERSION);
else console.log(await install(process.argv[2] ?? join(homedir(), ".bun", "bin"), process.argv[3] === "--verify-cache"));
