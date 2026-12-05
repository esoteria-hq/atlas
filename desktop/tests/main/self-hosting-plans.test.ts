// The user's own Claude Code and Codex at the first launch: whether each is installed and signed in
// to the plan, its own sign-in in the browser, and installing the pinned build of a missing one
// (main/self-hosting/plan-programs.ts, plan-installs.ts). Stand-ins answer as the real programs
// do (Claude Code 2.1.332's `auth status --json` and `auth login`, Codex 0.172.0's `login status`
// and `login`), in a throwaway home folder, which is also the root the installers' absolute places
// (/opt/homebrew/bin, /usr/local/bin) resolve under: this computer's own programs never answer.
import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import {
  chmodSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join, win32 } from "node:path";
import { describe, expect, it, vi } from "vitest";
import type { PlanName } from "../../src/shared/self-hosting";
import { findProgram, planPrograms, signInPage } from "../../src/main/self-hosting/plan-programs";
import { installPlanProgram, PINS } from "../../src/main/self-hosting/plan-installs";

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
    printf 'Opening browser to sign in…\\nIf the browser didn'"'"'t open, visit:\\nhttps://claude.ai/oauth/authorize?code=true&state=s1\\nPaste code here if prompted > '
    while [ ! -f "$here/browser-done" ]; do sleep 0.05; done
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
    echo "Starting local login server on http://localhost:1455."
    echo "If your browser did not open, navigate to this URL to authenticate:"
    echo ""
    echo "https://auth.openai.com/oauth/authorize?response_type=code&state=s2"
    while [ ! -f "$here/browser-done" ]; do sleep 0.05; done
    echo "Logged in using ChatGPT" > "$here/codex-signed-in"
    exit 0 ;;
esac
exit 2
`;

/** Whether the stand-ins, which are sh scripts, run here: Windows runs a program only as an .exe, so
 * a PC's lookup and install are tested on their own. */
const STAND_INS_RUN = process.platform !== "win32";

function home(): { home: string; bin: string } {
  const folder = mkdtempSync(join(tmpdir(), "atlas-plans-"));
  const bin = join(folder, ".local", "bin");
  mkdirSync(bin, { recursive: true });
  return { home: folder, bin };
}

function place(bin: string, name: string, script: string): void {
  writeFileSync(join(bin, name), script);
  chmodSync(join(bin, name), 0o755);
}

function programs(at: string, opened: string[] = []) {
  return planPrograms({
    home: at,
    root: at,
    environment: async () => ({ PATH: "/usr/bin:/bin", HOME: at }),
    install: async () => undefined,
    open: async (url) => void opened.push(url),
    log: () => undefined,
  });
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

  it.runIf(STAND_INS_RUN)(
    "Claude Code is signed in only to a Claude plan, never with a key",
    async () => {
      const { home: at, bin } = home();
      place(bin, "claude", CLAUDE);
      const check = () => programs(at).check("claude");

      expect(await check()).toBe("signed-out");
      writeFileSync(join(bin, "claude-signed-in"), "console");
      expect(await check()).toBe("signed-out");
      writeFileSync(join(bin, "claude-signed-in"), "claude.ai");
      expect(await check()).toBe("signed-in");
    },
  );

  // Driven 2026-11-30, run 2026-11-30-04-28-07-139: the first check after setting up read a
  // signed-in Claude Code as signed out; a reload read it signed in.
  it.runIf(STAND_INS_RUN)(
    "Claude Code's status reads signed in though it says something else on its error output",
    async () => {
      const { home: at, bin } = home();
      place(bin, "claude", CLAUDE);
      writeFileSync(join(bin, "claude-signed-in"), "claude.ai");
      writeFileSync(join(bin, "first-run"), "");

      expect(await programs(at).check("claude")).toBe("signed-in");
    },
  );

  it.runIf(STAND_INS_RUN)("Codex is signed in only with ChatGPT, never with a key", async () => {
    const { home: at, bin } = home();
    place(bin, "codex", CODEX);
    const check = () => programs(at).check("chatgpt");

    expect(await check()).toBe("signed-out");
    writeFileSync(join(bin, "codex-signed-in"), "Logged in using an API key - sk-proj-***ABCDE");
    expect(await check()).toBe("signed-out");
    writeFileSync(join(bin, "codex-signed-in"), "Logged in using ChatGPT");
    expect(await check()).toBe("signed-in");
  });
});

describe("signing a program in to the plan", () => {
  it.runIf(STAND_INS_RUN).each<[PlanName, string, string, string]>([
    ["claude", "claude", CLAUDE, "https://claude.ai/oauth/authorize?code=true&state=s1"],
    [
      "chatgpt",
      "codex",
      CODEX,
      "https://auth.openai.com/oauth/authorize?response_type=code&state=s2",
    ],
  ])(
    "%s: the program's own sign-in runs until the browser finishes, and Open again opens its page",
    async (name, command, script, page) => {
      const { home: at, bin } = home();
      place(bin, command, script);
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

  it.runIf(STAND_INS_RUN)("Back stops a sign-in going, and nothing is opened after", async () => {
    const { home: at, bin } = home();
    place(bin, "codex", CODEX);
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
const TAR =
  process.platform === "win32"
    ? win32.join(process.env["SystemRoot"] ?? "C:\\Windows", "System32", "tar.exe")
    : "tar";

/** Runs a program to its end in `home`: the system's own, tar among them (Windows's own on a PC). */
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
  it.runIf(STAND_INS_RUN)(
    "installs Claude Code by its own install step, from a build that matches its pinned sum",
    async () => {
      const { home: at } = home();
      const build = `#!/bin/sh
[ "$1" = install ] || exit 2
mkdir -p "$HOME/.local/share/claude/versions" "$HOME/.local/bin"
printf '%s' "$2" > "$HOME/.local/share/claude/versions/installed"
cp "$0" "$HOME/.local/share/claude/versions/$2"
ln -sf "$HOME/.local/share/claude/versions/$2" "$HOME/.local/bin/claude"
`;
      const fetched: string[] = [];

      await installPlanProgram("claude", {
        home: at,
        computer: "darwin-arm64",
        download: async (url, file) => {
          fetched.push(url);
          writeFileSync(file, build);
          return sha256(build);
        },
        run: runIn(at),
        pins: {
          ...PINS,
          claude: {
            version: "2.1.332",
            builds: {
              "darwin-arm64": {
                url: "https://downloads.claude.ai/claude-code-releases/2.1.332/darwin-arm64/claude",
                sha256: sha256(build),
              },
            },
          },
        },
      });

      expect(fetched).toEqual([
        "https://downloads.claude.ai/claude-code-releases/2.1.332/darwin-arm64/claude",
      ]);
      expect(readFileSync(join(at, ".local/share/claude/versions/installed"), "utf8")).toBe(
        "2.1.332",
      );
      expect(findProgram("claude", { PATH: "/usr/bin" }, at, at, "darwin")).toBe(
        join(at, ".local", "bin", "claude"),
      );
    },
  );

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
    const packing = mkdtempSync(join(tmpdir(), "atlas-codex-archive-"));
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
    const packing = mkdtempSync(join(tmpdir(), "atlas-codex-archive-"));
    writeFileSync(join(packing, "codex-x86_64-pc-windows-msvc.exe"), "MZ codex");
    const archive = join(packing, "codex.tar.gz");
    expect(
      await runIn(at)("tar", ["-czf", archive, "-C", packing, "codex-x86_64-pc-windows-msvc.exe"]),
    ).toBe(0);
    const bytes = readFileSync(archive);
    const programs: string[] = [];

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

    expect(programs).toEqual([
      win32.join(process.env["SystemRoot"] ?? "C:\\Windows", "System32", "tar.exe"),
    ]);
    expect(readFileSync(join(at, ".local", "bin", "codex.exe"), "utf8")).toBe("MZ codex");
    expect(existsSync(join(at, ".local", "bin", "codex"))).toBe(false);
    expect(findProgram("chatgpt", { Path: "C:\\Windows" }, at, at, "win32")).toBe(
      join(at, ".local", "bin", "codex.exe"),
    );
  });
});
