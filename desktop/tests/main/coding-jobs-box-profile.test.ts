// What a coding job's box profile lets be read, decided from its text as sandbox-exec decides it
// (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md).
import { describe, expect, it } from "vitest";
import type { MacCodingAgent } from "../../src/contract/generated";
import { jobBoxProfile, macJobBox } from "../../src/main/coding-jobs/box";

describe("a coding job's box profile", () => {
  const home = "/Users/dana";
  const folder = `${home}/Atlas/coding-jobs/job-0123456789abcdef01234567`;
  const readable = (agent: MacCodingAgent) =>
    readsFile(
      jobBoxProfile({
        folder,
        home,
        accountHome: home,
        atlasFolders: [`${home}/Library/Application Support/Atlas`, `${home}/.atlas`],
        programs: [],
        temp: "/private/var/folders/xy/T",
        ownTemp: "/private/tmp/atlas-0123456789ab",
        agent,
      }),
    );
  const agents = ["atlas", "claude_code", "codex"] as const;

  it("reads no place where keys and sign-ins are kept at any depth, a certificate bundle in one neither", () => {
    for (const agent of agents) {
      for (const path of [
        `${home}/Documents/old-mac/.aws/credentials`,
        `${home}/Documents/project/.ssh/config`,
        `/System/Volumes/Data${home}/Documents/old-mac/.AWS/credentials`,
        `/Volumes/Backup/Users/dana/.gnupg/pubring.kbx`,
        `${home}/Work/site/.docker/config.json`,
        `${home}/Work/site/.kube/config`,
        `${home}/.config/gh/hosts.yml`,
        `${home}/.config/git/credentials`,
        `${home}/Documents/old-mac/.config/gh/hosts.yml`,
        `${home}/Documents/old-mac/Library/Keychains/login.keychain-db`,
        `${home}/Documents/old-mac/Library/Application Support/Google/Chrome/Default/Cookies`,
        `${home}/Documents/project/.ssh/certifi/cacert.pem`,
      ]) {
        expect(readable(agent)(path), `${agent}: ${path}`).toBe(false);
      }
    }
  });

  it("reads a project's look-alikes and its certificate bundle, and keeps Docker's folder off-limits at home alone", () => {
    for (const agent of agents) {
      const reads = readable(agent);
      for (const path of [
        `${home}/Work/site/.docker/Dockerfile`,
        `${home}/Work/site/.sshrc`,
        `${home}/Work/my.aws/notes.md`,
        `${home}/Work/site/.venv/lib/python3.12/site-packages/certifi/cacert.pem`,
        `${folder}/repo/.env`,
      ]) {
        expect(reads(path), `${agent}: ${path}`).toBe(true);
      }
      for (const path of [
        `${home}/.docker/run/docker.sock`,
        `${home}/.kube/config`,
        `${home}/.azure/msal_token_cache.json`,
      ]) {
        expect(reads(path), `${agent}: ${path}`).toBe(false);
      }
    }
  });

  it("keeps each coding agent's credentials and state private from the other agents", () => {
    const profileOf = (agent: MacCodingAgent) =>
      jobBoxProfile({
        folder,
        home,
        accountHome: home,
        atlasFolders: [`${home}/Library/Application Support/Atlas`, `${home}/.atlas`],
        programs: [],
        temp: "/private/var/folders/xy/T",
        ownTemp: "/private/tmp/atlas-0123456789ab",
        agent,
      });

    for (const path of [
      `${home}/.claude/.credentials.json`,
      `${home}/.claude/settings.json`,
      `${home}/.claude.json`,
      `${home}/.codex/auth.json`,
    ]) {
      expect(readable("atlas")(path), `atlas read ${path}`).toBe(false);
      expect(writesFile(profileOf("atlas"))(path), `atlas write ${path}`).toBe(false);
    }

    expect(readable("claude_code")(`${home}/.claude/.credentials.json`)).toBe(true);
    expect(writesFile(profileOf("claude_code"))(`${home}/.claude.json`)).toBe(true);
    expect(readable("claude_code")(`${home}/.codex/auth.json`)).toBe(false);
    expect(writesFile(profileOf("claude_code"))(`${home}/.codex/auth.json`)).toBe(false);

    expect(readable("codex")(`${home}/.codex/auth.json`)).toBe(true);
    expect(writesFile(profileOf("codex"))(`${home}/.codex/auth.json`)).toBe(true);
    expect(readable("codex")(`${home}/.claude/.credentials.json`)).toBe(false);
    expect(writesFile(profileOf("codex"))(`${home}/.claude.json`)).toBe(false);
  });

  it("writes no branch another worktree has checked out, nor moves a folder it is in, its own Work branch still", () => {
    const common = `${home}/code/billing/.git`;
    const lines = jobBoxProfile({
      folder,
      home,
      accountHome: home,
      atlasFolders: [],
      programs: [],
      temp: "/private/var/folders/xy/T",
      ownTemp: "/private/tmp/atlas-0123456789ab",
      agent: "atlas",
      project: {
        checkout: `${home}/code/billing`,
        common,
        admin: `${common}/worktrees/repo`,
        held: ["main", "fix/login"],
      },
    }).split("\n");
    const lastWrite = (rule: string, filter: string) =>
      lines.reduce(
        (last, line, at) =>
          line.startsWith(`(${rule} file-write* `) && line.includes(filter) ? at : last,
        -1,
      );

    const writable = lastWrite("allow", `(subpath "${common}")`);

    for (const branch of ["main", "fix/login"]) {
      const ref = `(literal "${common}/refs/heads/${branch}")`;
      expect(lastWrite("deny", ref), branch).toBeGreaterThan(writable);
    }
    for (const above of ["refs", "refs/heads", "refs/heads/fix"]) {
      expect(lastWrite("deny", `(literal "${common}/${above}")`), above).toBeGreaterThan(writable);
    }
    expect(lines.join("\n")).not.toContain("refs/heads/atlas");
  });

  it("writes no packed-refs, so a packed-only checked-out branch can't be dropped or edited, but makes its lock, which every ref deletion takes", () => {
    const common = `${home}/code/billing/.git`;
    for (const held of [["main"], []]) {
      const lines = jobBoxProfile({
        folder,
        home,
        accountHome: home,
        atlasFolders: [],
        programs: [],
        temp: "/private/var/folders/xy/T",
        ownTemp: "/private/tmp/atlas-0123456789ab",
        agent: "atlas",
        project: {
          checkout: `${home}/code/billing`,
          common,
          admin: `${common}/worktrees/repo`,
          held,
        },
      }).split("\n");
      const lastWrite = (rule: string, filter: string) =>
        lines.reduce(
          (last, line, at) =>
            line.startsWith(`(${rule} file-write* `) && line.includes(filter) ? at : last,
          -1,
        );

      const writable = lastWrite("allow", `(subpath "${common}")`);

      expect(lastWrite("deny", `(literal "${common}/packed-refs")`), held.join()).toBeGreaterThan(
        writable,
      );
      expect(lines.join("\n")).not.toContain(`${common}/packed-refs.lock`);
    }
  });

  it("makes no lock of the user's staged work or settings, nor of another worktree's staged work, and never makes the project shallow", () => {
    const common = `${home}/code/billing/.git`;
    const admin = `${common}/worktrees/repo`;
    const lines = jobBoxProfile({
      folder,
      home,
      accountHome: home,
      atlasFolders: [],
      programs: [],
      temp: "/private/var/folders/xy/T",
      ownTemp: "/private/tmp/atlas-0123456789ab",
      agent: "atlas",
      project: { checkout: `${home}/code/billing`, common, admin, held: [] },
    }).split("\n");
    const lastWrite = (rule: string, filter: string) =>
      lines.reduce(
        (last, line, at) =>
          line.startsWith(`(${rule} file-write* `) && line.includes(filter) ? at : last,
        -1,
      );
    const writable = lastWrite("allow", `(subpath "${common}")`);

    for (const name of ["index.lock", "config.lock", "shallow", "shallow.lock"]) {
      expect(lastWrite("deny", `(literal "${common}/${name}")`), name).toBeGreaterThan(writable);
    }
    const others = lastWrite("deny", "/(HEAD|index|index\\.lock|");
    expect(others).toBeGreaterThan(writable);
    expect(lines[others]).toContain(`(require-not (subpath "${admin}"))`);
    for (const name of ["HEAD.lock", "packed-refs.lock"]) {
      expect(lastWrite("deny", `(literal "${common}/${name}")`), name).toBe(-1);
    }
  });

  it("makes no link anywhere in the project's git folder, which git outside would append a reflog through", () => {
    const common = `${home}/code/billing/.git`;
    const lines = jobBoxProfile({
      folder,
      home,
      accountHome: home,
      atlasFolders: [],
      programs: [],
      temp: "/private/var/folders/xy/T",
      ownTemp: "/private/tmp/atlas-0123456789ab",
      agent: "atlas",
      project: { checkout: `${home}/code/billing`, common, admin: null, held: [] },
    }).split("\n");
    const writable = lines.reduce(
      (last, line, at) =>
        line.startsWith("(allow file-write") && line.includes(`"${common}"`) ? at : last,
      -1,
    );

    const noLinks = lines.indexOf(
      `(deny file-write-create (require-all (vnode-type SYMLINK) (subpath "${common}")))`,
    );

    expect(writable).toBeGreaterThan(-1);
    expect(noLinks).toBeGreaterThan(writable);
  });

  it("reads the keychain's files at home only for the user's Claude Code", () => {
    const keychain = `${home}/Library/Keychains/login.keychain-db`;

    expect(readable("claude_code")(keychain)).toBe(true);
    expect(readable("claude_code")(`/System/Volumes/Data${keychain}`)).toBe(true);
    expect(readable("atlas")(keychain)).toBe(false);
    expect(readable("codex")(keychain)).toBe(false);
  });

  it("reads no file named as a secret among the keychain's files, not for the user's Claude Code either", () => {
    for (const agent of agents) {
      for (const path of [
        `${home}/Library/Keychains/server.pem`,
        `${home}/Library/Keychains/certifi/cacert.pem`,
        `${home}/Library/Keychains/.env`,
      ]) {
        expect(readable(agent)(path), `${agent}: ${path}`).toBe(false);
      }
    }
  });

  it("explicitly permits sysctl-read for Go and native runtimes without weakening isolation", () => {
    const profile = jobBoxProfile({
      folder,
      home,
      accountHome: home,
      atlasFolders: [`${home}/Library/Application Support/Atlas`, `${home}/.atlas`],
      programs: [],
      temp: "/private/var/folders/xy/T",
      ownTemp: "/private/tmp/atlas-0123456789ab",
      agent: "atlas",
      wholeFolder: true,
    });

    expect(profile.split("\n")).toContain("(allow sysctl-read)");
    expect(profile).not.toContain("(deny sysctl-read)");
    expect(profile).not.toContain("(deny file-ioctl)");
    expect(writesFile(profile)(`${folder}/main.go`)).toBe(true);
    expect(writesFile(profile)(`${home}/Documents/outside.txt`)).toBe(false);
    expect(readsFile(profile)(`${home}/.config/gh/hosts.yml`)).toBe(false);
    expect(profile).toContain("(deny network-outbound (remote unix-socket))");
  });
});

/**
 * As sandbox-exec decides: the last `file-read*` rule whose regex or subpath matches wins, else
 * `(allow default)`.
 */
function readsFile(profile: string): (path: string) => boolean {
  const filter = /\((regex #"((?:[^"\\]|\\.)*)"|subpath "((?:[^"\\]|\\.)*)")\)/g;
  const rules = profile.split("\n").flatMap((line) => {
    const verdict = /^\((allow|deny) file-read\* /.exec(line)?.[1];
    if (verdict === undefined) return [];
    const matches = [...line.matchAll(filter)].map(([, , regex, subpath]) =>
      regex !== undefined
        ? (path: string) => new RegExp(regex.replace(/\\"/g, '"')).test(path)
        : (path: string) => {
            const root = (subpath ?? "").replace(/\\(.)/g, "$1");
            return path === root || path.startsWith(`${root}/`);
          },
    );
    return [{ allows: verdict === "allow", matches }];
  });
  return (path) =>
    rules.reduce(
      (allowed, rule) => (rule.matches.some((matches) => matches(path)) ? rule.allows : allowed),
      true,
    );
}

function writesFile(profile: string): (path: string) => boolean {
  const filter = /\((regex #"((?:[^"\\]|\\.)*)"|subpath "((?:[^"\\]|\\.)*)")\)/g;
  const rules = profile.split("\n").flatMap((line) => {
    if (line === "(deny file-write*)") return [{ allows: false, matches: [() => true] }];
    const verdict = /^\((allow|deny) file-write\* /.exec(line)?.[1];
    if (verdict === undefined) return [];
    const matches = [...line.matchAll(filter)].map(([, , regex, subpath]) =>
      regex !== undefined
        ? (path: string) => new RegExp(regex.replace(/\\"/g, '"')).test(path)
        : (path: string) => {
            const root = (subpath ?? "").replace(/\\(.)/g, "$1");
            return path === root || path.startsWith(`${root}/`);
          },
    );
    return [{ allows: verdict === "allow", matches }];
  });
  return (path) =>
    rules.reduce(
      (allowed, rule) => (rule.matches.some((matches) => matches(path)) ? rule.allows : allowed),
      true,
    );
}

describe("a Mac's box for coding jobs", () => {
  const computer = {
    home: "/Users/dana",
    accountHome: "/Users/dana",
    atlasFolders: ["/Users/dana/.atlas"],
    programs: [],
    temp: "/private/var/folders/xy/T",
  };
  const job = {
    folder: "/Users/dana/Atlas/coding-jobs/job-0123456789abcdef01234567",
    agent: "atlas" as const,
    temp: "/private/tmp/atlas-0123456789ab",
    project: null,
    path: undefined,
  };

  it("runs a job's commands in sandbox-exec, sealed by the job's profile", () => {
    const made = macJobBox(computer, () => true).around(job);

    expect(made).toMatchObject({
      program: "/usr/bin/sandbox-exec",
      args: ["-p", expect.any(String)],
    });
    expect("args" in made && made.args[1]).toContain(job.folder);
  });

  it("refuses the job, never running it unboxed, on a Mac with no sandbox-exec", () => {
    expect(macJobBox(computer, () => false).around(job)).toEqual({
      refused: "This Mac has no sandbox-exec to seal a coding job in, so the job didn't start.",
    });
  });
});
