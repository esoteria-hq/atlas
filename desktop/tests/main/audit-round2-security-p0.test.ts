// Round 2 Audit P0 regressions: Group A (Security, Sandboxes, Glances Privacy, Mac Files).
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import type { DesktopGlancesParams, Glance } from "../../src/contract/generated";
import { jobBoxProfile } from "../../src/main/coding-jobs/box";
import { collected, pushWorkBranch, type Run } from "../../src/main/coding-jobs/push";
import { isUnconnectedAccount } from "../../src/main/glances/app-accounts";
import { GlanceOutbox, type GlanceLine } from "../../src/main/glances/outbox";
import { GlanceTally } from "../../src/main/glances/tally";
import { macFileChanges } from "../../src/main/mac-files/changes";
import { TestMac } from "./anywhere-mac";

const temps: string[] = [];
function tempDir(prefix: string): string {
  const dir = mkdtempSync(join(tmpdir(), prefix));
  temps.push(dir);
  return dir;
}

afterEach(() => {
  for (const dir of temps.splice(0)) rmSync(dir, { recursive: true, force: true });
});

function git(cwd: string, ...args: string[]): string {
  return execFileSync("git", args, {
    cwd,
    encoding: "utf8",
    env: {
      ...process.env,
      GIT_AUTHOR_NAME: "Test",
      GIT_AUTHOR_EMAIL: "test@example.com",
      GIT_COMMITTER_NAME: "Test",
      GIT_COMMITTER_EMAIL: "test@example.com",
    },
  }).trim();
}

describe("P0.1: coding-jobs pushWorkBranch never executes repo .git/config commands outside the box", () => {
  it("blocks core.alternateRefsCommand RCE and refuses repos with objects/info/alternates", async () => {
    const scratch = tempDir("atlas-push-rce-");
    const remote = join(scratch, "remote.git");
    const repo = join(scratch, "repo");
    const alt = join(scratch, "alt.git");
    const copies = join(scratch, "copies");
    const pwned = join(scratch, "pwned");
    mkdirSync(remote);
    mkdirSync(repo);
    mkdirSync(alt);

    git(remote, "init", "--bare", "-b", "main");
    git(alt, "init", "--bare", "-b", "main");
    git(repo, "init", "-b", "main");
    writeFileSync(join(repo, "hello.txt"), "hi\n");
    git(repo, "add", "hello.txt");
    git(repo, "commit", "-m", "initial");
    git(repo, "checkout", "-b", "atlas/work");
    writeFileSync(join(repo, "hello.txt"), "changed\n");
    git(repo, "add", "hello.txt");
    git(repo, "commit", "-m", "work");

    // Plant an alternate and core.alternateRefsCommand that would run on unsandboxed upload-pack.
    mkdirSync(join(repo, ".git", "objects", "info"), { recursive: true });
    writeFileSync(join(repo, ".git", "objects", "info", "alternates"), `${join(alt, "objects")}\n`);
    git(repo, "config", "core.alternateRefsCommand", `touch '${pwned}' #`);

    const run: Run = (command, cwd) =>
      collected({ program: "/bin/sh", args: ["-c", command] }, cwd, process.env);

    const result = await pushWorkBranch(
      run,
      copies,
      {
        jobId: "job-rce",
        repository: repo,
        to: { url: remote, pr: null },
        branch: "atlas/work",
        start: null,
        lastPushed: null,
        title: "Work",
        draft: false,
        prUrl: null,
      },
      "summary",
    );

    expect(existsSync(pwned)).toBe(false);
    expect(result.not_pushed).toContain("Nothing was pushed");
  });

  it("jobs.ts bundles the branch inside the sandbox before pushWorkBranch fetches it", () => {
    const jobsTs = readFileSync(join(__dirname, "../../src/main/coding-jobs/jobs.ts"), "utf8");
    expect(jobsTs).toContain("bundle create");
  });
});

describe("P0.2: macOS coding-job box isolates ~/.claude and ~/.codex per agent", () => {
  const home = "/Users/dana";
  const folder = `${home}/Atlas/coding-jobs/job-0123456789abcdef01234567`;
  const profileFor = (agent: "atlas" | "claude_code" | "codex") =>
    jobBoxProfile({
      folder,
      home,
      accountHome: home,
      atlasFolders: [`${home}/.atlas`],
      programs: [],
      temp: "/private/var/folders/xy/T",
      ownTemp: "/private/tmp/atlas-0123456789ab",
      agent,
    });

  it("denies ~/.claude and ~/.codex reads and writes for atlas agent", () => {
    const profile = profileFor("atlas");
    expect(profile).not.toMatch(/\(allow file-write\*[^\n]*\.claude/);
    expect(profile).not.toMatch(/\(allow file-write\*[^\n]*\.codex/);
    expect(profile).toContain(`(deny file-read* `);
    expect(profile).toMatch(/\(deny file-read\*[^\n]*\[cC\]\[lL\]\[aA\]\[uU\]\[dD\]\[eE\]/);
    expect(profile).toMatch(/\(deny file-read\*[^\n]*\[cC\]\[oO\]\[dD\]\[eE\]\[xX\]/);
  });

  it("allows only ~/.claude for claude_code and only ~/.codex for codex", () => {
    const claudeProfile = profileFor("claude_code");
    expect(claudeProfile).toMatch(/\(allow file-write\*[^\n]*\.claude/);
    expect(claudeProfile).not.toMatch(/\(allow file-write\*[^\n]*\.codex/);
    expect(claudeProfile).toMatch(/\(deny file-read\*[^\n]*\[cC\]\[oO\]\[dD\]\[eE\]\[xX\]/);

    const codexProfile = profileFor("codex");
    expect(codexProfile).toMatch(/\(allow file-write\*[^\n]*\.codex/);
    expect(codexProfile).not.toMatch(/\(allow file-write\*[^\n]*\.claude/);
    expect(codexProfile).toMatch(/\(deny file-read\*[^\n]*\[cC\]\[lL\]\[aA\]\[uU\]\[dD\]\[eE\]/);
  });
});

describe("P0.3: Glances outbox isolates accounts and clears on sign-out", () => {
  const sampleGlance = (id: string): Glance => ({
    id,
    taken_at: 1_700_000_000,
    app: "Notes",
    bundle_id: "com.apple.Notes",
    title: "Private Note",
    url: null,
    text: "Secret from account A",
  });

  it("does not queue while signed out and drops Account A glances when Account B signs in", async () => {
    const dir = tempDir("atlas-glances-owner-");
    let currentOwner: string | null = null;
    const sent: DesktopGlancesParams[] = [];
    const line: GlanceLine = {
      state: "open",
      once: async (_method, params) => {
        sent.push(params);
      },
      onState: () => () => undefined,
    };
    const outbox = new GlanceOutbox({
      directory: dir,
      line,
      deviceId: () => "dev-1",
      switchedOn: () => true,
      signedIn: () => currentOwner,
      tally: new GlanceTally(() => undefined),
    });

    // While signed out, nothing is queued.
    await outbox.put(sampleGlance("signed-out-1"));
    currentOwner = "owner-a";
    await outbox.put(sampleGlance("acct-a-1"));

    // Account B signs in and sends.
    currentOwner = "owner-b";
    await outbox.send();

    expect(sent).toEqual([]);
  });

  it("desktop main stops glances and forgets glance outbox on sign-out", () => {
    const mainIndex = readFileSync(join(__dirname, "../../src/main/index.ts"), "utf8");
    const signOutStart = mainIndex.indexOf("answerSignOut(");
    const signOutBlock = mainIndex.slice(signOutStart, signOutStart + 500);
    expect(signOutBlock).toContain("forgetGlanceOutbox");
    expect(signOutBlock).toContain("glances?.stop");
  });
});

describe("P0.4: Glances blocks unconnected Windows Outlook and Thunderbird mailboxes", () => {
  it("recognizes Windows Outlook and Mozilla Thunderbird display names without bundleId", () => {
    const connected = new Map([["microsoft" as const, new Set(["work@acme.com"])]]);
    for (const app of ["Outlook", "Outlook (new)", "Outlook (classic)", "Mozilla Thunderbird"]) {
      expect(
        isUnconnectedAccount({ app, title: "Inbox - personal@gmail.com" }, connected),
        app,
      ).toBe(true);
    }
  });
});

describe("P0.5: mac-files write and change (replace: true) guard directories and secret trees", () => {
  it("refuses files.write with replace: true when target is an existing directory", async () => {
    const mac = new TestMac();
    temps.push(mac.home, mac.volumes);
    const folder = join(mac.home, "Documents", "important-folder");
    mkdirSync(folder, { recursive: true });
    writeFileSync(join(folder, "keep.txt"), "precious");

    const handlers = macFileChanges(mac.ports);
    await expect(
      handlers["files.write"]({
        path: "~/Documents/important-folder",
        upload: "0123456789abcdef",
        offset: 0,
        data: Buffer.from("overwrite").toString("base64"),
        end: true,
        replace: true,
      }),
    ).rejects.toThrow(/folder/i);
    expect(mac.trashed).toEqual([]);
    expect(existsSync(join(folder, "keep.txt"))).toBe(true);
  });

  it("refuses files.change with replace: true when destination directory contains a secret file", async () => {
    const mac = new TestMac();
    temps.push(mac.home, mac.volumes);
    const src = join(mac.home, "Documents", "new-dir");
    const dst = join(mac.home, "Documents", "secret-dir");
    mkdirSync(src, { recursive: true });
    mkdirSync(dst, { recursive: true });
    writeFileSync(join(src, "a.txt"), "hello");
    writeFileSync(join(dst, ".env"), "API_KEY=secret");

    const handlers = macFileChanges(mac.ports);
    await expect(
      handlers["files.change"]({
        action: "rename",
        path: "~/Documents/new-dir",
        to: null,
        name: "secret-dir",
        replace: true,
      }),
    ).rejects.toThrow();
    expect(mac.trashed).toEqual([]);
    expect(existsSync(join(dst, ".env"))).toBe(true);
  });
});
