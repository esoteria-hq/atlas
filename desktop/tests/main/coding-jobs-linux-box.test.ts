// A coding job's box on Linux as bubblewrap's arguments, checked on any computer, for what the
// real box's tests (coding-jobs-linux-box-real.test.ts, which prove what a job sees) don't set up:
// the user's tools and caches by where each is, the folders never bound back, the files of a git
// folder that aren't there, and a processor the box refuses
// (docs/adr/2026-12-05-a-coding-job-on-linux-is-boxed-by-bubblewrap.md).
import { describe, expect, it } from "vitest";
import type { MacCodingAgent } from "../../src/contract/generated";
import type { ProjectGit } from "../../src/main/coding-jobs/box";
import { linuxBoxArgs, linuxJobBox } from "../../src/main/coding-jobs/linux-box";
import type { Look } from "../../src/main/coding-jobs/look";

const HOME = "/home/dana";
const FOLDER = `${HOME}/Atlas/coding-jobs/job-0123`;
const OWN_TEMP = "/tmp/atlas-0123";
const PROGRAM = `${HOME}/.config/Atlas/coding-agent`;

/** A computer where `folders` and `files` are, `links` lead elsewhere, and nothing else is. */
function computer({
  folders = [],
  files = [],
  links = {},
}: {
  folders?: string[];
  files?: string[];
  links?: Record<string, string>;
}): Look {
  const system = ["/", "/tmp", "/var/tmp", "/run", "/media", "/mnt", HOME, "/run/systemd/resolve"];
  const allFiles = new Set(["/run/systemd/resolve/stub-resolv.conf", ...files]);
  const allFolders = new Set(
    [...system, ...folders, ...allFiles].flatMap((path) =>
      path
        .split("/")
        .map((_, at, names) => names.slice(0, at + 1).join("/") || "/")
        .filter((place) => !allFiles.has(place)),
    ),
  );
  const allLinks: Record<string, string> = {
    "/etc/resolv.conf": "/run/systemd/resolve/stub-resolv.conf",
    ...links,
  };
  return {
    found: (path) => {
      const real = allLinks[path] ?? path;
      if (allFolders.has(real)) return { real, folder: true };
      if (allFiles.has(real)) return { real, folder: false };
      return null;
    },
    names: (folder) =>
      [...allFolders, ...allFiles]
        .filter(
          (path) => path.startsWith(`${folder}/`) && !path.slice(folder.length + 1).includes("/"),
        )
        .map((path) => path.slice(folder.length + 1)),
  };
}

function argsFor(
  look: Look,
  {
    path = "/usr/bin:/bin",
    agent = "atlas",
    project = null,
  }: { path?: string; agent?: MacCodingAgent; project?: ProjectGit | null } = {},
): string[] {
  return linuxBoxArgs(
    {
      folder: FOLDER,
      home: HOME,
      accountHome: HOME,
      atlasFolders: [`${HOME}/.config/Atlas`, `${HOME}/.atlas`, `${HOME}/Atlas/coding-jobs`],
      programs: [PROGRAM],
      ownTemp: OWN_TEMP,
      agent,
      project,
      path,
    },
    look,
  );
}

/** What the box shows at each place, in the order bubblewrap makes it: `empty`, `read <from>`,
 * `write <from>`, `read-only` (made read-only where it is), `nothing` (an empty file that keeps
 * nothing written to it). The later at a place wins. */
function mounts(args: string[]): [string, string][] {
  const shown: [string, string][] = [];
  for (let at = 0; at < args.length; at += 1) {
    const flag = args[at];
    if (flag === "--tmpfs") shown.push([args[++at] ?? "", "empty"]);
    else if (flag === "--dev-bind" && args[at + 1] === "/dev/null") {
      shown.push([args[(at += 2)] ?? "", "nothing"]);
    } else if (flag === "--ro-bind")
      shown.push([args[at + 2] ?? "", `read ${args[(at += 2) - 1]}`]);
    else if (flag === "--bind") shown.push([args[at + 2] ?? "", `write ${args[(at += 2) - 1]}`]);
    else if (flag === "--remount-ro") shown.push([args[++at] ?? "", "read-only"]);
    else if (flag === "--dev" || flag === "--proc" || flag === "--cap-drop") at += 1;
  }
  return shown;
}

/** What the box shows at `place`: the last mount there, or of the nearest folder above it. */
function shownAt(args: string[], place: string): string | undefined {
  const all = mounts(args);
  for (let at = all.length - 1; at >= 0; at -= 1) {
    const [where, what] = all[at] ?? ["", ""];
    if (place === where || place.startsWith(where === "/" ? "/" : `${where}/`)) {
      return place === where ? what : `${what} (from ${where})`;
    }
  }
  return undefined;
}

describe("a coding job's box on Linux", () => {
  it("binds back read-only the language managers' tools and a PATH folder where its link leads, never one that is gone", () => {
    const look = computer({
      folders: [`${HOME}/.nvm`, `${HOME}/.cargo/bin`, `${HOME}/dotfiles/bin`],
      links: { [`${HOME}/bin`]: `${HOME}/dotfiles/bin` },
    });

    const args = argsFor(look, { path: `${HOME}/bin:/usr/bin:${HOME}/gone/bin` });

    expect(shownAt(args, `${HOME}/bin`)).toBe(`read ${HOME}/dotfiles/bin`);
    expect(shownAt(args, `${HOME}/dotfiles/bin`)).toBe(`read ${HOME}/dotfiles/bin`);
    expect(shownAt(args, `${HOME}/.nvm`)).toBe(`read ${HOME}/.nvm`);
    expect(shownAt(args, `${HOME}/.cargo/bin`)).toBe(`read ${HOME}/.cargo/bin`);
    expect(shownAt(args, `${HOME}/gone/bin`)).toBe(`empty (from ${HOME})`);
  });

  it("binds back writable the build tools' caches and the user's own coding agent's state, never Atlas's coding agent's", () => {
    const look = computer({
      folders: [
        `${HOME}/.cache`,
        `${HOME}/.npm`,
        `${HOME}/.claude`,
        `${HOME}/.codex`,
        `${HOME}/.m2`,
      ],
      files: [`${HOME}/.claude.json`, `${HOME}/.claude.json.backup`],
    });

    const claude = argsFor(look, { agent: "claude_code" });
    const atlas = argsFor(look, { agent: "atlas" });

    for (const args of [claude, atlas]) {
      expect(shownAt(args, `${HOME}/.cache`)).toBe(`write ${HOME}/.cache`);
      expect(shownAt(args, `${HOME}/.npm`)).toBe(`write ${HOME}/.npm`);
      expect(shownAt(args, `${HOME}/.m2/repository`)).toBe(`empty (from ${HOME})`);
    }
    expect(shownAt(claude, `${HOME}/.claude`)).toBe(`write ${HOME}/.claude`);
    expect(shownAt(claude, `${HOME}/.claude.json`)).toBe(`write ${HOME}/.claude.json`);
    expect(shownAt(claude, `${HOME}/.claude.json.backup`)).toBe(
      `write ${HOME}/.claude.json.backup`,
    );
    expect(shownAt(claude, `${HOME}/.codex`)).toBe(`empty (from ${HOME})`);
    expect(shownAt(argsFor(look, { agent: "codex" }), `${HOME}/.codex`)).toBe(
      `write ${HOME}/.codex`,
    );
    expect(shownAt(atlas, `${HOME}/.claude/skills`)).toBe(`empty (from ${HOME})`);
    expect(shownAt(atlas, `${HOME}/.claude.json`)).toBe(`empty (from ${HOME})`);
  });

  it("binds back no tool folder that is or holds an off-limits place, and covers a secret place inside one it binds", () => {
    const look = computer({
      folders: [
        HOME,
        `${HOME}/.atlas/bin`,
        `${HOME}/.ssh/bin`,
        `${HOME}/.mozilla/bin`,
        `${HOME}/.config/Atlas/bin`,
        `${HOME}/.config`,
        `${HOME}/tools/bin`,
        `${HOME}/tools/bin/.ssh`,
        `${HOME}/.cache`,
        `${HOME}/.cache/.aws`,
      ],
      files: [`${HOME}/tools/bin/.netrc`],
    });

    const args = argsFor(look, {
      path: [
        HOME,
        "/home",
        `${HOME}/.atlas/bin`,
        `${HOME}/.ssh/bin`,
        `${HOME}/.mozilla/bin`,
        `${HOME}/.config/Atlas/bin`,
        `${HOME}/.config`,
        `${HOME}/tools/bin`,
      ].join(":"),
    });

    expect(shownAt(args, HOME)).toBe("empty");
    expect(mounts(args).filter(([at]) => at === "/home")).toEqual([]);
    for (const place of [
      ".atlas/bin",
      ".ssh/bin",
      ".mozilla/bin",
      ".config/Atlas/bin",
      ".config",
    ]) {
      expect(shownAt(args, `${HOME}/${place}`), place).toBe(`empty (from ${HOME})`);
    }
    expect(shownAt(args, `${HOME}/tools/bin/node`)).toBe(
      `read ${HOME}/tools/bin (from ${HOME}/tools/bin)`,
    );
    expect(shownAt(args, `${HOME}/tools/bin/.ssh/id_rsa`)).toBe(
      `empty (from ${HOME}/tools/bin/.ssh)`,
    );
    expect(shownAt(args, `${HOME}/tools/bin/.netrc`)).toBe("nothing");
    expect(shownAt(args, `${HOME}/.cache/.aws/credentials`)).toBe(
      `empty (from ${HOME}/.cache/.aws)`,
    );
  });

  it("keeps writable caches and agent state writable even when PATH also names them, and covers secrets through symlinks", () => {
    const look = computer({
      folders: [`${HOME}/.npm`, `${HOME}/.claude`, `${HOME}/real-tools`, `${HOME}/real-tools/.ssh`],
      files: [`${HOME}/real-tools/.ssh/id_rsa`, `${HOME}/real-tools/.netrc`],
      links: { [`${HOME}/linked-tools`]: `${HOME}/real-tools` },
    });
    const args = argsFor(look, {
      agent: "claude_code",
      path: `${HOME}/.npm:${HOME}/.claude:${HOME}/linked-tools`,
    });

    expect(shownAt(args, `${HOME}/.npm/pkg`)).toBe(`write ${HOME}/.npm (from ${HOME}/.npm)`);
    expect(shownAt(args, `${HOME}/.claude/settings.json`)).toBe(
      `write ${HOME}/.claude (from ${HOME}/.claude)`,
    );
    expect(shownAt(args, `${HOME}/real-tools/.ssh/id_rsa`)).toBe(
      `empty (from ${HOME}/real-tools/.ssh)`,
    );
    expect(shownAt(args, `${HOME}/linked-tools/.ssh/id_rsa`)).toBe(
      `empty (from ${HOME}/linked-tools/.ssh)`,
    );
    expect(shownAt(args, `${HOME}/linked-tools/.netrc`)).toBe("nothing");
  });

  describe("for a job in a side copy of a Project folder", () => {
    const checkout = `${HOME}/code/billing`;
    const common = `${checkout}/.git`;
    const admin = `${common}/worktrees/repo`;
    const project = { checkout, common, admin, held: [] };
    const gitFolder = (more: string[] = []) =>
      computer({
        folders: [
          ...["hooks", "info", "objects/info", "objects/pack", "refs/heads", "logs"].map(
            (place) => `${common}/${place}`,
          ),
          `${common}/worktrees/mine`,
          admin,
        ],
        files: [
          `${checkout}/login.py`,
          ...["config", "HEAD", "index", "description"].map((name) => `${common}/${name}`),
          ...["gitdir", "commondir", "HEAD"].map((name) => `${admin}/${name}`),
          `${common}/worktrees/mine/HEAD`,
          ...more,
        ],
      });

    it("lets the job make none of the files git outside trusts where there are none: the side copy's own settings, packed refs, a shallow list", () => {
      const args = argsFor(gitFolder(), { project });

      expect(shownAt(args, `${admin}/gitdir`)).toBe(`read ${admin}/gitdir`);
      expect(shownAt(args, `${admin}/config.worktree`)).toBe("nothing");
      expect(shownAt(args, `${common}/packed-refs`)).toBe("nothing");
      expect(shownAt(args, `${common}/shallow`)).toBe("nothing");
    });

    it("keeps a git folder's own packed refs, and an objects/info it lacks unwritable", () => {
      const look = gitFolder([`${common}/packed-refs`]);
      const lacking: Look = {
        ...look,
        found: (path) => (path === `${common}/objects/info` ? null : look.found(path)),
      };

      const args = argsFor(lacking, { project: { ...project, admin: null } });

      expect(shownAt(args, `${common}/packed-refs`)).toBe(`read ${common}/packed-refs`);
      expect(shownAt(args, `${common}/objects/info`)).toBe("read-only");
      expect(shownAt(args, `${common}/objects/info/alternates`)).toBe(
        `read-only (from ${common}/objects/info)`,
      );
      expect(shownAt(args, admin)).toBe(`read ${common}/worktrees (from ${common}/worktrees)`);
    });
  });
});

describe("a coding job's box on a Linux computer it can't keep from local sockets", () => {
  it("refuses the job rather than run it unboxed, on any processor but x86-64 and ARM64", () => {
    for (const arch of ["ia32", "arm", "riscv64", "ppc64", "s390x"]) {
      const box = linuxJobBox(
        {
          home: HOME,
          accountHome: HOME,
          atlasFolders: [`${HOME}/.atlas`],
          programs: [],
          filter: `${HOME}/.config/Atlas/coding-job-filter`,
          arch,
        },
        () => ({ bwrap: "/usr/bin/bwrap" }),
        computer({ folders: [FOLDER] }),
      );

      expect(
        box.around({ folder: FOLDER, agent: "atlas", temp: OWN_TEMP, project: null, path: "" }),
        arch,
      ).toEqual({
        refused:
          "Coding jobs on Linux run only on x86-64 and ARM64 computers, where Atlas can keep a job from reaching other programs through local sockets, so the job didn't start.",
      });
    }
  });
});
