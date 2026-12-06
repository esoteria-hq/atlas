// A coding job's box on Linux as bubblewrap's arguments, checked on any computer: the home folder
// hidden but for what the job needs, and the system's shared places hidden too
// (docs/adr/2026-12-05-a-coding-job-on-linux-is-boxed-by-bubblewrap.md). What bubblewrap does
// with them is proven on Linux by coding-jobs-linux-box-real.test.ts.
import { describe, expect, it } from "vitest";
import type { MacCodingAgent } from "../../src/contract/generated";
import type { ProjectGit } from "../../src/main/coding-jobs/box";
import { type Look, linuxBoxArgs, linuxJobBox } from "../../src/main/coding-jobs/linux-box";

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
  it("shows the system read-only, the home folder and the shared places empty, and the job's own places back", () => {
    const args = argsFor(computer({ folders: [PROGRAM, FOLDER] }));

    expect(args.slice(0, 3)).toEqual(["--ro-bind", "/", "/"]);
    expect(args.at(-1)).toBe("--");
    expect(args).toEqual(
      expect.arrayContaining([
        "--unshare-pid",
        "--unshare-ipc",
        "--new-session",
        "--die-with-parent",
      ]),
    );
    expect(args.join(" ")).toContain("--cap-drop ALL");
    expect(args.join(" ")).not.toContain("--unshare-net");
    for (const place of ["/tmp", "/var/tmp", "/run", "/media", "/mnt", HOME]) {
      expect(shownAt(args, place), place).toBe("empty");
    }
    expect(shownAt(args, `${HOME}/.ssh/id_rsa`)).toBe(`empty (from ${HOME})`);
    expect(shownAt(args, FOLDER)).toBe(`read ${FOLDER}`);
    expect(shownAt(args, `${FOLDER}/job.json`)).toBe(`read ${FOLDER} (from ${FOLDER})`);
    expect(shownAt(args, `${FOLDER}/repo`)).toBe(`write ${FOLDER}/repo`);
    expect(shownAt(args, `${FOLDER}/state`)).toBe(`write ${FOLDER}/state`);
    expect(shownAt(args, OWN_TEMP)).toBe(`write ${OWN_TEMP}`);
    expect(shownAt(args, `${PROGRAM}/opencode`)).toBe(`read ${PROGRAM} (from ${PROGRAM})`);
    // Ubuntu's /etc/resolv.conf leads into /run, which is otherwise hidden.
    expect(shownAt(args, "/run/systemd/resolve")).toBe("read /run/systemd/resolve");
    expect(shownAt(args, "/run/user/1000/bus")).toBe("empty (from /run)");
  });

  it("binds back read-only the user's tools in the home folder: its PATH's folders and the language managers' there", () => {
    const look = computer({
      folders: [
        `${HOME}/.local/bin`,
        `${HOME}/.nvm`,
        `${HOME}/.cargo/bin`,
        `${HOME}/dotfiles/bin`,
        `${HOME}/.local`,
      ],
      links: { [`${HOME}/bin`]: `${HOME}/dotfiles/bin` },
    });

    const args = argsFor(look, {
      path: `${HOME}/.local/bin:${HOME}/bin:/usr/local/bin:/usr/bin:${HOME}/gone/bin`,
    });

    expect(shownAt(args, `${HOME}/.local/bin/claude`)).toBe(
      `read ${HOME}/.local/bin (from ${HOME}/.local/bin)`,
    );
    expect(shownAt(args, `${HOME}/bin`)).toBe(`read ${HOME}/dotfiles/bin`);
    expect(shownAt(args, `${HOME}/dotfiles/bin`)).toBe(`read ${HOME}/dotfiles/bin`);
    expect(shownAt(args, `${HOME}/.nvm`)).toBe(`read ${HOME}/.nvm`);
    expect(shownAt(args, `${HOME}/.cargo/bin`)).toBe(`read ${HOME}/.cargo/bin`);
    expect(shownAt(args, "/usr/local/bin")).toBe("read / (from /)");
    expect(shownAt(args, `${HOME}/gone/bin`)).toBe(`empty (from ${HOME})`);
    expect(shownAt(args, `${HOME}/.local/share/keyrings`)).toBe(`empty (from ${HOME})`);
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

    it("shows its git folder as a throwaway folder: objects, refs and logs writable, and the side copy's own folder but for where it points", () => {
      const args = argsFor(gitFolder(), { project });

      expect(shownAt(args, `${checkout}/login.py`)).toBe(`empty (from ${HOME})`);
      expect(shownAt(args, common)).toBe("empty");
      for (const place of ["objects", "refs", "logs"]) {
        expect(shownAt(args, `${common}/${place}`), place).toBe(`write ${common}/${place}`);
      }
      for (const place of ["config", "HEAD", "index", "hooks", "info", "description"]) {
        expect(shownAt(args, `${common}/${place}`), place).toBe(`read ${common}/${place}`);
      }
      expect(shownAt(args, `${common}/objects/info`)).toBe(`read ${common}/objects/info`);
      expect(shownAt(args, `${common}/worktrees/mine/HEAD`)).toBe(
        `read ${common}/worktrees (from ${common}/worktrees)`,
      );
      expect(shownAt(args, admin)).toBe(`write ${admin}`);
      expect(shownAt(args, `${admin}/HEAD`)).toBe(`write ${admin} (from ${admin})`);
      expect(shownAt(args, `${admin}/gitdir`)).toBe(`read ${admin}/gitdir`);
      expect(shownAt(args, `${admin}/commondir`)).toBe(`read ${admin}/commondir`);
      expect(shownAt(args, `${admin}/config.worktree`)).toBe("nothing");
      // What git outside the box would follow, were it made there: it is made in the throwaway
      // folder, or can't be.
      expect(shownAt(args, `${common}/commondir`)).toBe(`empty (from ${common})`);
      expect(shownAt(args, `${common}/packed-refs`)).toBe("nothing");
      expect(shownAt(args, `${common}/shallow`)).toBe("nothing");
    });

    it("pins every folder down to a checked-out branch, and seals a packed one's at its first missing folder", () => {
      const look = gitFolder([
        `${common}/refs/heads/team/fix/login`,
        `${common}/logs/HEAD`,
        `${common}/logs/refs/heads/team/fix/login`,
        `${common}/logs/refs/heads/release/v2`,
      ]);

      const args = argsFor(look, {
        project: { ...project, held: ["team/fix/login", "release/v2"] },
      });

      for (const folder of ["refs/heads", "refs/heads/team", "refs/heads/team/fix"]) {
        expect(shownAt(args, `${common}/${folder}`), folder).toBe(`write ${common}/${folder}`);
      }
      for (const folder of ["refs", "refs/heads", "refs/heads/team", "refs/heads/release"]) {
        const at = `${common}/logs/${folder}`;
        expect(shownAt(args, at), folder).toBe(`write ${at}`);
      }
      expect(shownAt(args, `${common}/refs/heads/team/fix/login`)).toBe(
        `read ${common}/refs/heads/team/fix/login`,
      );
      expect(shownAt(args, `${common}/refs/heads/release`)).toBe("read-only");
      expect(shownAt(args, `${common}/refs/heads/release/v2`)).toBe(
        `read-only (from ${common}/refs/heads/release)`,
      );
      for (const log of ["HEAD", "refs/heads/team/fix/login", "refs/heads/release/v2"]) {
        expect(shownAt(args, `${common}/logs/${log}`), log).toBe(`read ${common}/logs/${log}`);
      }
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
