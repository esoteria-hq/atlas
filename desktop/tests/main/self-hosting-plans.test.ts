// The user's own Claude Code and Codex at the first launch: whether each is installed and signed in
// to the plan, its own sign-in in the browser, and installing the pinned build of a missing one
// (main/self-hosting/plan-programs.ts, plan-installs.ts). Stand-ins answer as the real programs
// do (Claude Code 2.1.332's `auth status --json` and `auth login`, Codex 0.172.0's `login status`
// and `login`), in a throwaway home folder, which is also the root the installers' absolute places
// (/opt/homebrew/bin, /usr/local/bin) resolve under: this computer's own programs never answer.
// The stand-ins are shell scripts on a Mac or Linux, and Node scripts run as an .exe on Windows
// (`windows-stand-in.ts`), where Claude Code and Codex are each an .exe.
import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import {
  chmodSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join, win32 } from "node:path";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import type { PlanName, PlanStep } from "../../src/shared/self-hosting";
import {
  findProgram,
  planPrograms,
  type PlanPrograms,
  signInPage,
} from "../../src/main/self-hosting/plan-programs";
import { installPlanProgram, PINS } from "../../src/main/self-hosting/plan-installs";
import { standIn, standInsReady } from "./windows-stand-in";

const CLAUDE = `#!/bin/sh
here=$(dirname "$0")
case "$1 $2" in
  "auth status")
    if [ -f "$here/claude-signed-in" ]; then
      [ -f "$here/first-run" ] && echo "Migrated your settings to the new location." >&2
      printf '{"loggedIn": true, "authMethod": "%s", "apiProvider": "firstParty"}\\n' "$(cat "$here/claude-signed-in")"
      exit 0
    fi
    printf '{"loggedIn": false, "authMethod": "none", "apiProvider": "firstParty"}\\n'
    exit 1 ;;
  "auth login")
    printf '%s\\n' "$$" > "$here/sign-in.pid"
    printf '%s' "$CLAUDE_CONFIG_DIR" > "$here/signed-in-folder"
    printf '%s' "$CLAUDE_SECURESTORAGE_CONFIG_DIR" > "$here/signed-in-keychain"
    printf 'Opening browser to sign in…\\nIf the browser didn'"'"'t open, visit:\\nhttps://claude.ai/oauth/authorize?code=true&state=s1\\nPaste code here if prompted > '
    while [ -d "$here" ] && [ ! -f "$here/browser-done" ]; do sleep 0.05; done
    [ -d "$here" ] || exit 1
    printf 'claude.ai' > "$here/claude-signed-in"
    exit 0 ;;
esac
exit 2
`;

const CODEX = `#!/bin/sh
here=$(dirname "$0")
case "$1 $2" in
  "login status")
    if [ -f "$here/codex-signed-in" ]; then cat "$here/codex-signed-in"; exit 0; fi
    echo "Not logged in" >&2
    exit 1 ;;
  "login ")
    printf '%s\\n' "$$" > "$here/sign-in.pid"
    printf '%s' "$CODEX_HOME" > "$here/signed-in-folder"
    echo "Starting local login server on http://localhost:1455."
    echo "If your browser did not open, navigate to this URL to authenticate:"
    echo ""
    echo "https://auth.openai.com/oauth/authorize?response_type=code&state=s2"
    while [ -d "$here" ] && [ ! -f "$here/browser-done" ]; do sleep 0.05; done
    [ -d "$here" ] || exit 1
    echo "Logged in using ChatGPT" > "$here/codex-signed-in"
    exit 0 ;;
esac
exit 2
`;

const WINDOWS = process.platform === "win32";

beforeAll(standInsReady, 120_000);

const CLAUDE_JS = `import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
const here = dirname(process.execPath);
const [verb, noun] = process.argv.slice(2);
if (\`\${verb} \${noun}\` === "auth status") {
  const signedIn = join(here, "claude-signed-in");
  if (existsSync(signedIn) && existsSync(join(here, "first-run")))
    process.stderr.write("Migrated your settings to the new location.\\n");
  const authMethod = existsSync(signedIn) ? readFileSync(signedIn, "utf8") : "none";
  const loggedIn = existsSync(signedIn);
  console.log(JSON.stringify({ loggedIn, authMethod, apiProvider: "firstParty" }));
  process.exitCode = loggedIn ? 0 : 1;
} else if (\`\${verb} \${noun}\` === "auth login") {
  writeFileSync(join(here, "sign-in.pid"), \`\${process.pid}\\n\`);
  writeFileSync(join(here, "signed-in-folder"), process.env.CLAUDE_CONFIG_DIR ?? "");
  writeFileSync(join(here, "signed-in-keychain"), process.env.CLAUDE_SECURESTORAGE_CONFIG_DIR ?? "");
  process.stdout.write("Opening browser to sign in…\\nIf the browser didn't open, visit:\\nhttps://claude.ai/oauth/authorize?code=true&state=s1\\nPaste code here if prompted > ");
  const waiting = setInterval(() => {
    if (!existsSync(here)) {
      clearInterval(waiting);
      return;
    }
    if (!existsSync(join(here, "browser-done"))) return;
    clearInterval(waiting);
    writeFileSync(join(here, "claude-signed-in"), "claude.ai");
  }, 50);
} else process.exitCode = 2;
`;

const CODEX_JS = `import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
const here = dirname(process.execPath);
const [verb, noun] = process.argv.slice(2);
if (verb === "login" && noun === "status") {
  const signedIn = join(here, "codex-signed-in");
  if (existsSync(signedIn)) console.log(readFileSync(signedIn, "utf8"));
  else console.error("Not logged in");
  process.exitCode = existsSync(signedIn) ? 0 : 1;
} else if (verb === "login" && noun === undefined) {
  writeFileSync(join(here, "sign-in.pid"), \`\${process.pid}\\n\`);
  writeFileSync(join(here, "signed-in-folder"), process.env.CODEX_HOME ?? "");
  console.log("Starting local login server on http://localhost:1455.");
  console.log("If your browser did not open, navigate to this URL to authenticate:");
  console.log("");
  console.log("https://auth.openai.com/oauth/authorize?response_type=code&state=s2");
  const waiting = setInterval(() => {
    if (!existsSync(here)) {
      clearInterval(waiting);
      return;
    }
    if (!existsSync(join(here, "browser-done"))) return;
    clearInterval(waiting);
    writeFileSync(join(here, "codex-signed-in"), "Logged in using ChatGPT\\n");
  }, 50);
} else process.exitCode = 2;
`;

const STAND_INS: Record<string, string> = { claude: CLAUDE_JS, codex: CODEX_JS };

const folders: string[] = [];
const activePlans: PlanPrograms[] = [];
const activeSignIns: Promise<PlanStep>[] = [];

async function removeFolder(folder: string): Promise<void> {
  await vi.waitFor(() => rmSync(folder, { recursive: true, force: true }), {
    timeout: 5_000,
    interval: 100,
  });
}

async function removeFolders(paths: string[]): Promise<void> {
  let firstError: unknown;
  for (const folder of paths) {
    try {
      await removeFolder(folder);
    } catch (error) {
      firstError ??= error;
    }
  }
  if (firstError !== undefined) throw firstError;
}

async function settleRuns(runs: Promise<unknown>[], timeoutMs: number): Promise<void> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  await Promise.race([
    Promise.allSettled(runs),
    new Promise<void>((resolve) => {
      timer = setTimeout(resolve, timeoutMs);
    }),
  ]);
  clearTimeout(timer);
}

afterEach(async () => {
  const plans = activePlans.splice(0);
  const signIns = activeSignIns.splice(0);
  if (signIns.length > 0) {
    for (const plan of plans) plan.stopAll();
    await new Promise((resolve) => setImmediate(resolve));
    for (const plan of plans) plan.stopAll();
    await settleRuns(signIns, WINDOWS ? 5_000 : 2_000);
  } else {
    for (const plan of plans) plan.stopAll();
  }
  await removeFolders(folders.splice(0));
});

function tempFolder(prefix: string): string {
  const folder = mkdtempSync(join(tmpdir(), prefix));
  folders.push(folder);
  return folder;
}

function home(): { home: string; bin: string } {
  const folder = tempFolder("atlas-plans-");
  const bin = join(folder, ".local", "bin");
  mkdirSync(bin, { recursive: true });
  return { home: folder, bin };
}

function place(bin: string, name: string, script: string): void {
  writeFileSync(join(bin, name), script);
  chmodSync(join(bin, name), 0o755);
}

/** Puts the stand-in of `command` in `bin`: its shell script, or on Windows its .exe. */
function placeProgram(bin: string, command: "claude" | "codex"): void {
  if (WINDOWS) standIn(join(bin, `${command}.exe`), STAND_INS[command] ?? "");
  else place(bin, command, command === "claude" ? CLAUDE : CODEX);
}

function programs(at: string, opened: string[] = []): PlanPrograms {
  const created = planPrograms({
    home: at,
    root: at,
    atlasHome: join(at, ".atlas"),
    environment: async () => ({
      PATH: "/usr/bin:/bin",
      HOME: at,
      // A Windows program finds the system's own files by it.
      ...(WINDOWS && { SystemRoot: process.env["SystemRoot"] }),
    }),
    install: async () => undefined,
    open: async (url) => void opened.push(url),
    log: () => undefined,
  });
  const tracked: PlanPrograms = {
    ...created,
    signIn: (...args) => {
      const pending = created.signIn(...args);
      activeSignIns.push(pending);
      return pending;
    },
  };
  activePlans.push(tracked);
  return tracked;
}

describe("checking the user's own programs", () => {
  it.each<[PlanName, string]>([
    ["claude", "claude"],
    ["chatgpt", "codex"],
  ])(
    "%s's program is missing when neither the PATH nor its installers' places hold it",
    async (name) => {
      const { home: at } = home();
      expect(await programs(at).check(name)).toBe("missing");
    },
  );

  it("finds a program where its installer put it, though launchd's PATH doesn't name it", () => {
    const { home: at, bin } = home();
    place(bin, "codex", CODEX);

    expect(findProgram("chatgpt", { PATH: "/usr/bin:/bin" }, at, at, "darwin")).toBe(
      join(bin, "codex"),
    );
  });

  it("on a PC finds each program's .exe on the Path, else in ~/.local/bin, where its installer leaves it off the Path", () => {
    const { home: at, bin } = home();
    place(bin, "claude.exe", CLAUDE);
    place(bin, "claude", CLAUDE);
    const elsewhere = join(at, "Programs", "Codex");
    mkdirSync(elsewhere, { recursive: true });
    place(elsewhere, "codex.exe", CODEX);
    // Windows names it Path, and a copy of its environment keeps that spelling.
    const env = { Path: `C:\\Windows\\system32;${elsewhere}` };

    expect(findProgram("claude", env, at, at, "win32")).toBe(join(bin, "claude.exe"));
    expect(findProgram("chatgpt", env, at, at, "win32")).toBe(join(elsewhere, "codex.exe"));
  });

  it("finds a program in its installers' absolute place, under the root it is given", () => {
    const { home: at } = home();
    const homebrew = join(at, "opt", "homebrew", "bin");
    mkdirSync(homebrew, { recursive: true });
    place(homebrew, "codex", CODEX);

    expect(findProgram("chatgpt", { PATH: "/usr/bin:/bin" }, at, at, "darwin")).toBe(
      join(homebrew, "codex"),
    );
  });

  it("Claude Code is signed in only to a Claude plan, never with a key", async () => {
    const { home: at, bin } = home();
    placeProgram(bin, "claude");
    const check = () => programs(at).check("claude");

    expect(await check()).toBe("signed-out");
    writeFileSync(join(bin, "claude-signed-in"), "console");
    expect(await check()).toBe("signed-out");
    writeFileSync(join(bin, "claude-signed-in"), "claude.ai");
    expect(await check()).toBe("signed-in");
  });

  it("Claude Code's status reads signed in though it says something else on its error output", async () => {
    const { home: at, bin } = home();
    placeProgram(bin, "claude");
    writeFileSync(join(bin, "claude-signed-in"), "claude.ai");
    writeFileSync(join(bin, "first-run"), "");

    expect(await programs(at).check("claude")).toBe("signed-in");
  });

  it("Codex is signed in only with ChatGPT, never with a key", async () => {
    const { home: at, bin } = home();
    placeProgram(bin, "codex");
    const check = () => programs(at).check("chatgpt");

    expect(await check()).toBe("signed-out");
    writeFileSync(join(bin, "codex-signed-in"), "Logged in using an API key - sk-proj-***ABCDE");
    expect(await check()).toBe("signed-out");
    writeFileSync(join(bin, "codex-signed-in"), "Logged in using ChatGPT");
    expect(await check()).toBe("signed-in");
  });
});

describe("signing a program in to the plan", () => {
  it.each<[PlanName, "claude" | "codex", string]>([
    ["claude", "claude", "https://claude.ai/oauth/authorize?code=true&state=s1"],
    ["chatgpt", "codex", "https://auth.openai.com/oauth/authorize?response_type=code&state=s2"],
  ])(
    "%s: the program's own sign-in runs until the browser finishes, and Open again opens its page",
    async (name, command, page) => {
      const { home: at, bin } = home();
      placeProgram(bin, command);
      const opened: string[] = [];
      const plans = programs(at, opened);

      const signing = plans.signIn(name);
      await vi.waitFor(async () => {
        await plans.openAgain(name);
        expect(opened).toEqual([page]);
      });
      writeFileSync(join(bin, "browser-done"), "");

      expect(await signing).toBe("done");
      expect(await plans.check(name)).toBe("signed-in");
    },
  );

  it("Back stops a sign-in going, and nothing is opened after", async () => {
    const { home: at, bin } = home();
    placeProgram(bin, "codex");
    const opened: string[] = [];
    const plans = programs(at, opened);
    const signing = plans.signIn("chatgpt");
    await new Promise((resolve) => setTimeout(resolve, 200));

    plans.cancel("chatgpt");

    expect(await signing).toBe("cancelled");
    await plans.openAgain("chatgpt");
    expect(opened).toEqual([]);
    expect(await plans.check("chatgpt")).toBe("signed-out");
  });

  it.each<[PlanName, "claude" | "codex"]>([
    ["claude", "claude"],
    ["chatgpt", "codex"],
  ])(
    "%s: an account for Atlas alone signs in to Atlas's own folder, never the terminal's",
    async (name, command) => {
      const { home: at, bin } = home();
      placeProgram(bin, command);
      const plans = programs(at);
      const atlasFolder = join(at, ".atlas", "plans", name);
      // Made before by an older Atlas, open to anyone on the computer.
      mkdirSync(join(at, ".atlas", "plans"), { recursive: true, mode: 0o755 });

      const signing = plans.signIn(name, "atlas");
      await vi.waitFor(() => expect(existsSync(join(bin, "signed-in-folder"))).toBe(true));
      writeFileSync(join(bin, "browser-done"), "");

      expect(await signing).toBe("done");
      expect(readFileSync(join(bin, "signed-in-folder"), "utf8")).toBe(atlasFolder);
      if (name === "claude")
        expect(readFileSync(join(bin, "signed-in-keychain"), "utf8")).toBe(atlasFolder);
      if (!WINDOWS) {
        expect(statSync(atlasFolder).mode & 0o777).toBe(0o700);
        expect(statSync(join(at, ".atlas", "plans")).mode & 0o777).toBe(0o700);
      }

      const own = plans.signIn(name);
      writeFileSync(join(bin, "browser-done"), "");
      expect(await own).toBe("done");
      expect(readFileSync(join(bin, "signed-in-folder"), "utf8")).toBe("");
      if (name === "claude") expect(readFileSync(join(bin, "signed-in-keychain"), "utf8")).toBe("");
    },
  );

  it("a missing program can't sign in", async () => {
    const { home: at } = home();
    expect(await programs(at).signIn("claude")).toBe("failed");
  });

  it("opens only a page on the program's own sign-in host", () => {
    expect(signInPage("claude", "visit: https://evil.example/claude.ai/oauth")).toBeNull();
    expect(signInPage("chatgpt", "go to https://claude.ai/oauth/authorize?x=1")).toBeNull();
    expect(
      signInPage("chatgpt", "server on http://localhost:1455.\nhttps://auth.openai.com/a?b=1"),
    ).toBe("https://auth.openai.com/a?b=1");
  });
});

/** Windows's own tar on a PC, where Git's GNU tar may come first on the Path. */
const TAR = WINDOWS ? win32.join(process.env["SystemRoot"] ?? "", "System32", "tar.exe") : "tar";

/** Runs a program to its end in `home`: the system's own, tar among them (Windows's own on a
 * PC). */
const runIn =
  (at: string) =>
  (program: string, args: readonly string[]): Promise<number | null> =>
    new Promise((resolve) => {
      const env =
        process.platform === "win32" ? { ...process.env } : { PATH: "/usr/bin:/bin", HOME: at };
      const child = spawn(program === "tar" ? TAR : program, [...args], { env });
      child.on("error", () => resolve(null));
      child.on("close", resolve);
    });

const sha256 = (bytes: string | Buffer) => createHash("sha256").update(bytes).digest("hex");

describe("installing a missing program", () => {
  it("installs Claude Code by its own install step, from a build that matches its pinned sum", async () => {
    const { home: at } = home();
    const computer = WINDOWS ? "win32-x64" : "darwin-arm64";
    const url = `https://downloads.claude.ai/claude-code-releases/2.1.332/${computer}/${WINDOWS ? "claude.exe" : "claude"}`;
    const build = WINDOWS
      ? `import { linkSync, mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
const [verb, version] = process.argv.slice(2);
if (verb !== "install") process.exit(2);
const home = ${JSON.stringify(at)};
const versions = join(home, ".local", "share", "claude", "versions");
mkdirSync(versions, { recursive: true });
mkdirSync(join(home, ".local", "bin"), { recursive: true });
writeFileSync(join(versions, "installed"), version);
linkSync(process.execPath, join(versions, version));
linkSync(join(versions, version), join(home, ".local", "bin", "claude.exe"));
`
      : `#!/bin/sh
[ "$1" = install ] || exit 2
mkdir -p "$HOME/.local/share/claude/versions" "$HOME/.local/bin"
printf '%s' "$2" > "$HOME/.local/share/claude/versions/installed"
cp "$0" "$HOME/.local/share/claude/versions/$2"
ln -sf "$HOME/.local/share/claude/versions/$2" "$HOME/.local/bin/claude"
`;
    const fetched: string[] = [];

    await installPlanProgram("claude", {
      home: at,
      computer,
      download: async (from, file) => {
        fetched.push(from);
        // On Windows the build is the stand-in's runner, linked: its sum is its script's.
        if (WINDOWS) standIn(file, build);
        else writeFileSync(file, build);
        return sha256(build);
      },
      run: runIn(at),
      pins: {
        ...PINS,
        claude: { version: "2.1.332", builds: { [computer]: { url, sha256: sha256(build) } } },
      },
    });

    expect(fetched).toEqual([url]);
    expect(readFileSync(join(at, ".local/share/claude/versions/installed"), "utf8")).toBe(
      "2.1.332",
    );
    expect(findProgram("claude", { PATH: "/usr/bin" }, at, at)).toBe(
      join(at, ".local", "bin", WINDOWS ? "claude.exe" : "claude"),
    );
  });

  it("refuses a build that doesn't match its pinned sum, and runs nothing of it", async () => {
    const { home: at } = home();
    const ran = vi.fn(async () => 0);

    await expect(
      installPlanProgram("claude", {
        home: at,
        computer: "darwin-arm64",
        download: async (_url, file) => {
          writeFileSync(file, "not Claude Code");
          return sha256("not Claude Code");
        },
        run: ran,
      }),
    ).rejects.toThrow(/didn't match its pinned SHA-256/);
    expect(ran).not.toHaveBeenCalled();
  });

  it("puts Codex's program at ~/.local/bin/codex, from its release's archive", async () => {
    const { home: at } = home();
    const packing = tempFolder("atlas-codex-archive-");
    writeFileSync(join(packing, "codex-aarch64-apple-darwin"), CODEX);
    chmodSync(join(packing, "codex-aarch64-apple-darwin"), 0o755);
    const archive = join(packing, "codex.tar.gz");
    expect(
      await runIn(at)("tar", ["-czf", archive, "-C", packing, "codex-aarch64-apple-darwin"]),
    ).toBe(0);
    const bytes = readFileSync(archive);

    await installPlanProgram("chatgpt", {
      home: at,
      computer: "darwin-arm64",
      download: async (url, file) => {
        expect(url).toBe(
          "https://github.com/openai/codex/releases/download/rust-v0.172.0/codex-aarch64-apple-darwin.tar.gz",
        );
        writeFileSync(file, bytes);
        return sha256(bytes);
      },
      run: runIn(at),
      pins: {
        ...PINS,
        chatgpt: {
          version: "0.172.0",
          builds: {
            "darwin-arm64": {
              url: "https://github.com/openai/codex/releases/download/rust-v0.172.0/codex-aarch64-apple-darwin.tar.gz",
              sha256: sha256(bytes),
            },
          },
        },
      },
    });

    const codex = join(at, ".local", "bin", "codex");
    expect(readFileSync(codex, "utf8")).toBe(CODEX);
    // Windows has no file modes: a program runs by its .exe name.
    if (process.platform !== "win32")
      expect(statSync(codex).mode.toString(8).slice(-3)).toBe("755");
    expect(existsSync(join(at, ".local", "bin", "codex.atlas-partial"))).toBe(false);
  });

  it("pins the Codex the engine's switches were proven on", () => {
    const engine = readFileSync(join(__dirname, "../../../atlas/harness/codex_program.py"), "utf8");
    expect(engine).toContain(`KNOWN_GOOD = "${PINS.chatgpt.version}"`);
  });

  it("pins the same builds as the engine's commands for Atlas on another computer", () => {
    const engine = readFileSync(join(__dirname, "../../../atlas/harness/plan_installs.py"), "utf8");
    expect(engine).toContain(`CLAUDE_VERSION = "${PINS.claude.version}"`);
    const sums = (name: string) => {
      const table = new RegExp(`^${name} = \\{([^}]*)\\}`, "m").exec(engine)?.[1] ?? "";
      return Object.fromEntries(
        [...table.matchAll(/"([\w-]+)": "([0-9a-f]{64})"/g)].map(([, at, sum]) => [at, sum]),
      );
    };
    const desktop = (name: "claude" | "chatgpt", only: (at: string) => boolean) =>
      Object.fromEntries(
        Object.entries(PINS[name].builds)
          .filter(([at]) => only(at))
          .map(([at, build]) => [at, build.sha256]),
      );
    expect(sums("CLAUDE_SUMS")).toEqual(desktop("claude", () => true));
    expect(sums("CODEX_WINDOWS_SUMS")).toEqual(desktop("chatgpt", (at) => at.startsWith("win32")));
  });

  it("has a build of each program for every Mac, Linux and Windows computer Atlas runs on", () => {
    for (const name of ["claude", "chatgpt"] as const) {
      expect(Object.keys(PINS[name].builds).sort()).toEqual([
        "darwin-arm64",
        "darwin-x64",
        "linux-arm64",
        "linux-x64",
        "win32-arm64",
        "win32-x64",
      ]);
    }
    expect(PINS.claude.builds["win32-x64"]?.url).toBe(
      "https://downloads.claude.ai/claude-code-releases/2.1.332/win32-x64/claude.exe",
    );
    expect(PINS.chatgpt.builds["win32-x64"]?.url).toBe(
      "https://github.com/openai/codex/releases/download/rust-v0.172.0/codex-x86_64-pc-windows-msvc.exe.tar.gz",
    );
  });

  it("gives an ARM PC each program's own ARM build", () => {
    expect(PINS.claude.builds["win32-arm64"]).toEqual({
      url: "https://downloads.claude.ai/claude-code-releases/2.1.332/win32-arm64/claude.exe",
      sha256: "3e5f5a60279364592f2be7b35a7812f8474e5c8ac809203ceb0a4b12bcd02f32",
    });
    expect(PINS.chatgpt.builds["win32-arm64"]).toEqual({
      url: "https://github.com/openai/codex/releases/download/rust-v0.172.0/codex-aarch64-pc-windows-msvc.exe.tar.gz",
      sha256: "40e175b2f2e5e5ec53ca233f79d3635e6a6bbd411a3a078a5292d64481f2d522",
    });
  });

  it("on a PC runs Claude Code's install step as claude.exe, which Windows runs only by that name", async () => {
    const { home: at } = home();
    const ran: { program: string; args: readonly string[] }[] = [];

    await installPlanProgram("claude", {
      home: at,
      computer: "win32-x64",
      download: async (_url, file) => {
        writeFileSync(file, "MZ");
        return sha256("MZ");
      },
      run: async (program, args) => {
        ran.push({ program, args });
        return 0;
      },
      pins: {
        ...PINS,
        claude: {
          version: "2.1.332",
          builds: {
            "win32-x64": { url: PINS.claude.builds["win32-x64"]?.url ?? "", sha256: sha256("MZ") },
          },
        },
      },
    });

    expect(ran).toEqual([
      { program: expect.stringMatching(/[/\\]claude\.exe$/), args: ["install", "2.1.332"] },
    ]);
  });

  // Git's GNU tar, first on a Path that holds Git's Unix tools, reads `C:\…` as another
  // computer's, so a PC unpacks with Windows's own.
  it("on a PC puts Codex's program at ~/.local/bin/codex.exe, unpacked by Windows's own tar", async () => {
    const { home: at } = home();
    const systemRoot = process.env["SystemRoot"];
    const packing = tempFolder("atlas-codex-archive-");
    writeFileSync(join(packing, "codex-x86_64-pc-windows-msvc.exe"), "MZ codex");
    const archive = join(packing, "codex.tar.gz");
    expect(
      await runIn(at)("tar", ["-czf", archive, "-C", packing, "codex-x86_64-pc-windows-msvc.exe"]),
    ).toBe(0);
    const bytes = readFileSync(archive);
    const programs: string[] = [];
    process.env["SystemRoot"] = "D:\\Windows";

    try {
      await installPlanProgram("chatgpt", {
        home: at,
        computer: "win32-x64",
        download: async (_url, file) => {
          writeFileSync(file, bytes);
          return sha256(bytes);
        },
        run: (program, args) => {
          programs.push(program);
          return runIn(at)("tar", args);
        },
        pins: {
          ...PINS,
          chatgpt: {
            version: "0.172.0",
            builds: {
              "win32-x64": {
                url: PINS.chatgpt.builds["win32-x64"]?.url ?? "",
                sha256: sha256(bytes),
              },
            },
          },
        },
      });
    } finally {
      if (systemRoot === undefined) delete process.env["SystemRoot"];
      else process.env["SystemRoot"] = systemRoot;
    }

    expect(programs).toEqual(["D:\\Windows\\System32\\tar.exe"]);
    expect(readFileSync(join(at, ".local", "bin", "codex.exe"), "utf8")).toBe("MZ codex");
    expect(existsSync(join(at, ".local", "bin", "codex"))).toBe(false);
    expect(findProgram("chatgpt", { Path: "C:\\Windows" }, at, at, "win32")).toBe(
      join(at, ".local", "bin", "codex.exe"),
    );
  });
});

function isAlive(pid: number): boolean {
  try {
    process.kill(pid, 0);
    return true;
  } catch {
    return false;
  }
}

describe("cleaning up after each test", () => {
  let left: { folders: string[]; pids: number[] } | null = null;

  it("stops unfinished fake Claude and Codex sign-ins and deletes temp folders when a test ends", async () => {
    const claude = home();
    placeProgram(claude.bin, "claude");
    const codex = home();
    placeProgram(codex.bin, "codex");
    const archive = tempFolder("atlas-codex-archive-");

    void programs(claude.home).signIn("claude");
    void programs(codex.home).signIn("chatgpt");

    const pidOf = (bin: string) =>
      vi.waitFor(
        () => {
          const line = /^(\d+)\n$/.exec(readFileSync(join(bin, "sign-in.pid"), "utf8"));
          if (!line) throw new Error("Sign-in stand-in has not written its PID yet");
          return Number(line[1]);
        },
        { timeout: WINDOWS ? 15_000 : 5_000 },
      );
    const pids = await Promise.all([pidOf(claude.bin), pidOf(codex.bin)]);
    left = { folders: [claude.home, codex.home, archive], pids };
    for (const pid of pids) expect(isAlive(pid)).toBe(true);
  });

  afterAll(async () => {
    if (!left) return;
    const { folders: leftFolders, pids } = left;
    left = null;
    try {
      for (const pid of pids) expect(isAlive(pid)).toBe(false);
      for (const folder of leftFolders) expect(existsSync(folder)).toBe(false);
    } finally {
      for (const pid of pids) {
        if (!isAlive(pid)) continue;
        try {
          process.kill(pid, "SIGKILL");
        } catch {
          continue;
        }
      }
      await removeFolders(leftFolders).catch(() => undefined);
    }
  });
});
