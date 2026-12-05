// Installing the user's own Claude Code or Codex when their plan needs it and it isn't on this
// computer, each its vendor's own build at the version Atlas pins, checked against its SHA-256
// before anything of it runs, with no Terminal, npm or Homebrew: what each vendor's own installer
// does (https://claude.ai/install.sh, https://chatgpt.com/codex/install.sh), without fetching
// their script. Claude Code: its build from Anthropic's release bucket, then its own `claude
// install <version>`, which puts it in ~/.local/bin as the script would. Codex: its build from its
// GitHub release, put at ~/.local/bin/codex, where its script puts it. On a PC both are `.exe`s in
// the same folder, which neither puts on the PATH. The engine finds both there
// (atlas/harness/claude_subscription.py, codex_subscription.py, INSTALL_PLACES).
import { createHash } from "node:crypto";
import { createWriteStream } from "node:fs";
import { chmod, copyFile, mkdir, mkdtemp, readdir, rename, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { basename, join, win32 } from "node:path";
import { Readable, Transform } from "node:stream";
import { pipeline } from "node:stream/promises";
import type { PlanName } from "../../shared/self-hosting";

/** A vendor's build of one program for one computer. */
export interface Build {
  readonly url: string;
  readonly sha256: string;
}

/** The pinned version of each plan's program and its build for each computer Atlas runs on,
 * keyed `<platform>-<arch>` as Node names them. Claude Code 2.1.332 is the one the Claude
 * subscription was proven on (2026-11-29, ESO-612); its sums are its release's manifest's
 * (downloads.claude.ai/claude-code-releases/2.1.332/manifest.json). Codex 0.172.0 is the version
 * the engine's switches were proven on (`codex_program.KNOWN_GOOD`); its sums are its GitHub
 * release's own digests. */
export const PINS: Readonly<
  Record<PlanName, { version: string; builds: Readonly<Record<string, Build>> }>
> = {
  claude: {
    version: "2.1.332",
    builds: {
      "darwin-arm64": claudeBuild(
        "darwin-arm64",
        "5b8214f8f082f3187420b27b4063b9b4f4d9412cd66ea436d6d1966ad582700f",
      ),
      "darwin-x64": claudeBuild(
        "darwin-x64",
        "3ceb285194091d45b150561ac5d58ab5a58cddcdc6d086f883039a652c037cfa",
      ),
      "linux-x64": claudeBuild(
        "linux-x64",
        "a2df1f41bb00250992926420d0063f89b127cb81abdd284dbefb80c50ff1d026",
      ),
      "linux-arm64": claudeBuild(
        "linux-arm64",
        "50c305fcb8912851ce774429131d94ed6f84edbe3d8d0ed7a59dade5d893acc0",
      ),
      "win32-x64": claudeBuild(
        "win32-x64",
        "e6652f9170a07df45f1db3e0520f1df0f7b385181ff74f70f49398a67b5fd320",
      ),
      "win32-arm64": claudeBuild(
        "win32-arm64",
        "3e5f5a60279364592f2be7b35a7812f8474e5c8ac809203ceb0a4b12bcd02f32",
      ),
    },
  },
  chatgpt: {
    version: "0.172.0",
    builds: {
      "darwin-arm64": codexBuild(
        "aarch64-apple-darwin",
        "bd121f8abd6b28b3fc476da04a348e25a83e89eda19d39107f68f8e966053092",
      ),
      "darwin-x64": codexBuild(
        "x86_64-apple-darwin",
        "10a0972a1535206305e7b0ce2b096ddb4253542b4ac1599265b2d0c0898d278a",
      ),
      "linux-x64": codexBuild(
        "x86_64-unknown-linux-musl",
        "a2342a8f7f68f088be30620ccfe9cb84162c93a6b56177855961cda3ed6be392",
      ),
      "linux-arm64": codexBuild(
        "aarch64-unknown-linux-musl",
        "0b99526c185a4425fe96a2214fb7b6a6a7f7c1471883b7afbebe97e15e83e79e",
      ),
      "win32-x64": codexBuild(
        "x86_64-pc-windows-msvc.exe",
        "95400b6b3f43f32ebdef9f02b444cc3fe7a9a16d10ce7db1dd8df7a7f5d584a4",
      ),
      "win32-arm64": codexBuild(
        "aarch64-pc-windows-msvc.exe",
        "40e175b2f2e5e5ec53ca233f79d3635e6a6bbd411a3a078a5292d64481f2d522",
      ),
    },
  },
};

function claudeBuild(platform: string, sha256: string): Build {
  return {
    url: `https://downloads.claude.ai/claude-code-releases/2.1.332/${platform}/${programFile("claude", platform)}`,
    sha256,
  };
}

function codexBuild(target: string, sha256: string): Build {
  return {
    url: `https://github.com/openai/codex/releases/download/rust-v0.172.0/codex-${target}.tar.gz`,
    sha256,
  };
}

/** A program's file name on a computer (`<platform>-<arch>`, or Node's platform): a PC runs a
 * program only by its `.exe` name. */
export function programFile(command: string, computer: string): string {
  return computer.startsWith("win32") ? `${command}.exe` : command;
}

export interface InstallPorts {
  /** The user's home folder. */
  readonly home: string;
  /** `<platform>-<arch>`, as Node names them. */
  readonly computer: string;
  /** Downloads `url` into `file`, resolving with its SHA-256 (hex). */
  download(url: string, file: string): Promise<string>;
  /** Runs a program to its end with the user's environment; resolves with its exit code. */
  run(program: string, args: readonly string[]): Promise<number | null>;
  readonly pins?: typeof PINS;
}

/** Installs `name`'s program at its pinned version. Throws, saying why for the log, when this
 * computer has no build, the download doesn't match its sum, or its install step fails; nothing
 * of a download that doesn't match is kept or run. */
export async function installPlanProgram(name: PlanName, ports: InstallPorts): Promise<void> {
  const pinned = (ports.pins ?? PINS)[name];
  const build = pinned.builds[ports.computer];
  if (!build) throw new Error(`no ${name} build for ${ports.computer}`);
  const scratch = await mkdtemp(join(tmpdir(), "atlas-plan-"));
  try {
    // Named as its release names it: claude.exe on a PC, which Windows won't run by another name.
    const file = join(scratch, basename(new URL(build.url).pathname));
    const sum = await ports.download(build.url, file);
    if (sum !== build.sha256) throw new Error(`${build.url} didn't match its pinned SHA-256`);
    if (name === "claude") await installClaudeCode(file, pinned.version, ports);
    else await installCodex(file, scratch, ports);
  } finally {
    await rm(scratch, { recursive: true, force: true });
  }
}

/** Claude Code's own install step, as its script runs it: the build installs its version. */
async function installClaudeCode(file: string, version: string, ports: InstallPorts) {
  await chmod(file, 0o755);
  const code = await ports.run(file, ["install", version]);
  if (code !== 0) throw new Error(`claude install ${version} exited ${String(code)}`);
}

/** Codex's archive holds one program, `codex-<target>`, put at ~/.local/bin/codex (codex.exe on a
 * PC) whole or not at all. */
async function installCodex(archive: string, scratch: string, ports: InstallPorts) {
  const unpacked = join(scratch, "unpacked");
  await mkdir(unpacked);
  // A PC's own tar: Git's GNU tar, first on a Path that holds Git's Unix tools, reads `C:\…` as
  // another computer's.
  const tar = ports.computer.startsWith("win32")
    ? win32.join(process.env["SystemRoot"] ?? "C:\\Windows", "System32", "tar.exe")
    : "tar";
  const untarred = await ports.run(tar, ["-xzf", archive, "-C", unpacked]);
  if (untarred !== 0) throw new Error(`tar exited ${String(untarred)}`);
  const program = (await readdir(unpacked)).find((entry) => entry.startsWith("codex-"));
  if (!program) throw new Error("the Codex archive held no program");
  const bin = join(ports.home, ".local", "bin");
  await mkdir(bin, { recursive: true });
  const partial = join(bin, "codex.atlas-partial");
  // The scratch folder may be on another disk than the home folder, where a rename can't go.
  await copyFile(join(unpacked, program), partial);
  await chmod(partial, 0o755);
  await rename(partial, join(bin, programFile("codex", ports.computer)));
}

/** Downloads `url` into `file`, hashing it on the way: a build is hundreds of megabytes, so it is
 * never held whole in memory. */
export async function download(url: string, file: string): Promise<string> {
  const response = await fetch(url, { redirect: "follow" });
  if (!response.ok || !response.body) throw new Error(`${url} answered ${response.status}`);
  const hash = createHash("sha256");
  const hashing = new Transform({
    transform(chunk: Buffer, _encoding, done) {
      hash.update(chunk);
      done(null, chunk);
    },
  });
  await pipeline(Readable.fromWeb(response.body), hashing, createWriteStream(file));
  return hash.digest("hex");
}
