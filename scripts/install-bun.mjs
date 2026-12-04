// Installs the one Bun the repo pins, the desktop's installer and script runner, checked against its npm integrity.
//
//   node scripts/install-bun.mjs [dir]   puts bun (bun.exe on Windows) in dir, ~/.bun/bin by default
//   node scripts/install-bun.mjs --version   prints the pinned version, as desktop/package.json's
//                                            packageManager names it
//
// CI runs it through .github/actions/bun, the Linux verify container through
// infra/verify-linux/verify.
// It fetches the platform's package from npm rather than through oven-sh/setup-bun: setup-bun
// downloads from Bun's GitHub releases, where a canary is one tag that moves with every build, so
// it can't hold a canary still; npm keeps each canary under its own version and checksum.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { chmodSync, copyFileSync, existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { homedir, tmpdir } from "node:os";
import { join } from "node:path";

// A canary, npm's name for Bun 1.4.6-canary.1: `bun lint`, which the desktop's lint moves to
// next, exists only in it, so one binary installs, runs the scripts and lints
// (docs/adr/2026-11-21-the-desktop-installs-and-runs-its-scripts-with-bun.md). Move to the first
// stable release that has `bun lint`.
export const VERSION = "1.4.5-canary.20261121.1";
const REVISION = "1.4.6-canary.1+b15f51302";

// Each platform's package and its integrity at VERSION, as npm's registry lists it
// (`dist.integrity` of @oven/<package>@<VERSION>).
const PACKAGES = {
  "linux-x64": ["bun-linux-x64", "sha512-T7q+fycJnWH7jFTXjsAKcXp49UXXL/RFROOUVxMjxDqnNeU8MB/uCreHvIENSykFQJp2d6hIeU/08PZNyvSCcg=="],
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

async function install(dir) {
  const platform = `${process.platform}-${process.arch}`;
  const found = PACKAGES[platform];
  if (!found) throw new Error(`No pinned Bun for ${platform}.`);
  const [name, integrity] = found;
  const exe = process.platform === "win32" ? "bun.exe" : "bun";
  const bun = join(dir, exe);
  if (existsSync(bun) && installed(bun) === REVISION) return bun;

  const url = `https://registry.npmjs.org/@oven/${name}/-/${name}-${VERSION}.tgz`;
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url}: ${response.status}`);
  const tarball = Buffer.from(await response.arrayBuffer());
  const got = `sha512-${createHash("sha512").update(tarball).digest("base64")}`;
  if (got !== integrity) throw new Error(`${url} isn't the pinned build: ${got}`);

  const scratch = mkdtempSync(join(tmpdir(), "atlas-bun-"));
  try {
    writeFileSync(join(scratch, "bun.tgz"), tarball);
    execFileSync("tar", ["-xzf", "bun.tgz", `package/bin/${exe}`], { cwd: scratch });
    mkdirSync(dir, { recursive: true });
    copyFileSync(join(scratch, "package", "bin", exe), bun);
    chmodSync(bun, 0o755);
  } finally {
    rmSync(scratch, { recursive: true, force: true });
  }
  const revision = installed(bun);
  if (revision !== REVISION) throw new Error(`${bun} reports ${revision}, not ${REVISION}.`);
  return bun;
}

if (process.argv[2] === "--version") console.log(VERSION);
else console.log(await install(process.argv[2] ?? join(homedir(), ".bun", "bin")));
