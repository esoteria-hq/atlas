// The user's Project folders found in a made-up home folder (`coding.projects`): each git project's
// name, `~/` path, branch and its origin: the GitHub repository it names, by https or ssh, else its
// address without its sign-in; never what is hidden, in ~/Library, off-limits, a dependency
// folder, behind a link or inside another project; nothing in a folder macOS keeps Atlas out of;
// and a walk that stops at its depth, its count and its time.
import { mkdirSync, mkdtempSync, realpathSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import type { DeviceAsk, GuardedFolder } from "../../src/contract/generated";
import { answerer, DeviceRefused } from "../../src/main/device/asks";
import { offLimitsOn } from "../../src/main/mac-files/off-limits";
import {
  findProjectFolders,
  type ProjectFolderPorts,
  projectFolders,
  remoteOf,
} from "../../src/main/project-folders/find";
import { ON_WINDOWS } from "./posix-only";

const homes: string[] = [];

function newHome(): string {
  const home = realpathSync(mkdtempSync(join(tmpdir(), "atlas-project-folders-")));
  homes.push(home);
  return home;
}

afterEach(() => {
  for (const home of homes.splice(0)) rmSync(home, { recursive: true, force: true });
});

function put(path: string, contents: string): void {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, contents);
}

/** A git project at `path` in `home`: its HEAD on `branch` (a commit when null), and `origin`'s
 * address in its config when given. */
function project(
  home: string,
  path: string,
  { branch = "main", origin }: { branch?: string | null; origin?: string } = {},
): void {
  const git = join(home, path, ".git");
  put(join(git, "HEAD"), branch === null ? `${"a".repeat(40)}\n` : `ref: refs/heads/${branch}\n`);
  put(
    join(git, "config"),
    "[core]\n\trepositoryformatversion = 0\n\tbare = false\n" +
      (origin === undefined
        ? ""
        : `[remote "origin"]\n\turl = ${origin}\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n`) +
      '[branch "main"]\n\tremote = origin\n',
  );
}

function portsFor(home: string, more: Partial<ProjectFolderPorts> = {}): ProjectFolderPorts {
  return {
    home,
    platform: "darwin",
    offLimits: offLimitsOn(home, [join(home, "Atlas/coding-jobs")], home),
    access: async () => "allowed",
    now: () => 0,
    ...more,
  };
}

describe("a project folder", () => {
  it.skipIf(ON_WINDOWS)(
    "says its name, path, branch and the GitHub repository its origin names",
    async () => {
      const home = newHome();
      project(home, "code/billing", { origin: "https://github.com/esoteria/billing.git" });
      project(home, "code/site", {
        branch: "redesign",
        origin: "git@github.com:esoteria/site.git",
      });
      project(home, "Developer/tools/cli", { origin: "ssh://git@github.com/rowan/cli" });
      project(home, "code/wiki", { origin: "https://gitlab.com/esoteria/wiki.git" });
      project(home, "code/sketch");
      project(home, "code/detached", { branch: null, origin: "github.com:rowan/detached" });

      const found = await findProjectFolders(portsFor(home));

      expect(found).toEqual({
        folders: [
          {
            name: "billing",
            path: "~/code/billing",
            branch: "main",
            origin: { kind: "github", repo: "esoteria/billing" },
          },
          {
            name: "detached",
            path: "~/code/detached",
            branch: null,
            origin: { kind: "github", repo: "rowan/detached" },
          },
          {
            name: "site",
            path: "~/code/site",
            branch: "redesign",
            origin: { kind: "github", repo: "esoteria/site" },
          },
          { name: "sketch", path: "~/code/sketch", branch: "main", origin: { kind: "none" } },
          {
            name: "wiki",
            path: "~/code/wiki",
            branch: "main",
            origin: { kind: "other", address: "https://gitlab.com/esoteria/wiki.git" },
          },
          {
            name: "cli",
            path: "~/Developer/tools/cli",
            branch: "main",
            origin: { kind: "github", repo: "rowan/cli" },
          },
        ],
        cut: false,
        not_allowed: [],
      });
    },
  );

  it.skipIf(ON_WINDOWS)(
    "sends a remote elsewhere by its address, never its sign-in, a home folder's as ~/",
    async () => {
      const home = newHome();
      project(home, "code/signed", {
        origin: "https://rowan:ghp_SECRETTOKEN0123@github.com/esoteria/signed",
      });
      project(home, "code/hosted", {
        origin: "https://rowan:glpat-SECRETTOKEN0123@gitlab.example.com/esoteria/hosted.git",
      });
      project(home, "code/lookalike", { origin: "https://github.com.example.net/esoteria/x.git" });
      project(home, "code/alias", { origin: "git@github-work:esoteria/alias.git" });
      project(home, "code/local", { origin: join(home, "remotes/local.git") });
      project(home, "code/elsewhere", { origin: "/srv/git/elsewhere.git" });
      project(home, "code/blank", { origin: "" });
      project(home, "code/long", { origin: `https://example.com/${"x".repeat(1100)}.git` });

      const found = await findProjectFolders(portsFor(home));

      expect(JSON.stringify(found)).not.toContain("SECRETTOKEN0123");
      expect(found.folders.map(({ name, origin }) => [name, origin])).toEqual([
        ["alias", { kind: "other", address: "git@github-work:esoteria/alias.git" }],
        ["blank", { kind: "none" }],
        ["elsewhere", { kind: "other", address: "/srv/git/elsewhere.git" }],
        ["hosted", { kind: "other", address: "https://gitlab.example.com/esoteria/hosted.git" }],
        ["local", { kind: "other", address: "~/remotes/local.git" }],
        ["long", { kind: "none" }],
        ["lookalike", { kind: "other", address: "https://github.com.example.net/esoteria/x.git" }],
        ["signed", { kind: "github", repo: "esoteria/signed" }],
      ]);
    },
  );

  it.each([
    ["https://user:p@ss@gitlab.com/a/b.git", "https://gitlab.com/a/b.git"],
    ["https://u:p%40q@host.example/a", "https://host.example/a"],
    ["HTTPS://glpat-TOKEN@host.example/x", "HTTPS://host.example/x"],
    ["https://oauth2:glpat-xyz@gitlab.com/a/b", "https://gitlab.com/a/b"],
    ["ssh://git:hunter2@host.example/a", "ssh://host.example/a"],
    ["git+ssh://u:pw@host.example/a", "git+ssh://host.example/a"],
    ["ssh://u:pw@[::1]:22/a", "ssh://[::1]:22/a"],
    ["https://host.example/a?private_token=abc", "https://host.example/a"],
    ["https://u:pw@host.example/a.git?token=abc&x=1", "https://host.example/a.git?x=1"],
    [
      "https://host.example/a?ref=main&access_key=k&X-Amz-Signature=s",
      "https://host.example/a?ref=main",
    ],
    ["https://host.example/a?ref=main", "https://host.example/a?ref=main"],
    ["git@host.example:a/b.git", "git@host.example:a/b.git"],
    ["file:///srv/x.git", "file:///srv/x.git"],
    ["/srv/git/x.git", "/srv/git/x.git"],
    ["../x.git", "../x.git"],
  ])("names a remote at %s as %s, without its sign-in", (url, address) => {
    expect(remoteOf(url)).toEqual({ kind: "other", address });
  });

  it.skipIf(ON_WINDOWS)(
    "is read from git's files, quoted and commented as git writes them",
    async () => {
      const home = newHome();
      put(join(home, "code/quoted/.git/HEAD"), "ref: refs/heads/feature/login\n");
      put(
        join(home, "code/quoted/.git/config"),
        '; a comment\n[remote "upstream"]\n\turl = git@github.com:someone/else.git\n' +
          '[Remote "origin"]\n\tURL = "git@github.com:esoteria/quoted.git" # where it came from\n',
      );

      const [quoted] = (await findProjectFolders(portsFor(home))).folders;

      expect(quoted).toEqual({
        name: "quoted",
        path: "~/code/quoted",
        branch: "feature/login",
        origin: { kind: "github", repo: "esoteria/quoted" },
      });
    },
  );

  it.skipIf(ON_WINDOWS)(
    "is a linked worktree too, its branch its own and its origin the project's",
    async () => {
      const home = newHome();
      project(home, "code/billing", { origin: "git@github.com:esoteria/billing.git" });
      const admin = join(home, "code/billing/.git/worktrees/billing-login");
      put(join(admin, "HEAD"), "ref: refs/heads/login\n");
      put(join(admin, "commondir"), "../..\n");
      put(join(home, "code/billing-login/.git"), `gitdir: ${admin}\n`);
      put(join(home, "code/elsewhere/.git"), "gitdir: /nowhere/at/all\n");

      const found = await findProjectFolders(portsFor(home));

      expect(found.folders).toEqual([
        {
          name: "billing",
          path: "~/code/billing",
          branch: "main",
          origin: { kind: "github", repo: "esoteria/billing" },
        },
        {
          name: "billing-login",
          path: "~/code/billing-login",
          branch: "login",
          origin: { kind: "github", repo: "esoteria/billing" },
        },
      ]);
    },
  );
});

describe("where the walk never looks", () => {
  it.skipIf(ON_WINDOWS)(
    "leaves out hidden, Library, dependency, off-limits, linked and inner folders",
    async () => {
      const home = newHome();
      project(home, "code/billing");
      project(home, "code/billing/packages/inner");
      project(home, ".dotfiles-backup/old");
      project(home, "Library/Developer/kept");
      project(home, "code/app/node_modules/left-pad");
      for (const folder of ["venv", "vendor", "target", "dist", "build", "__pycache__"]) {
        project(home, `code/app/${folder}/dep`);
      }
      project(home, "Atlas/coding-jobs/job-0123abcd/repo");
      project(home, "Applications/Tool.app/Contents/src");
      mkdirSync(join(home, "links"));
      symlinkSync(join(home, "code"), join(home, "links/code"));

      const found = await findProjectFolders(portsFor(home));

      expect(found.folders.map((each) => each.path)).toEqual(["~/code/billing"]);
    },
  );

  it.skipIf(ON_WINDOWS)(
    "on Linux, leaves out snap's folder, and walks ~/Library and a folder named like a Mac app",
    async () => {
      const home = newHome();
      project(home, "snap/code/common/kept");
      project(home, "Library/notes");
      project(home, "code/billing.app");
      project(home, ".var/app/com.example.Editor/data/kept");

      const found = await findProjectFolders(portsFor(home, { platform: "linux" }));

      expect(found.folders.map((each) => each.path)).toEqual([
        "~/Library/notes",
        "~/code/billing.app",
      ]);
    },
  );

  it.skipIf(ON_WINDOWS)("walks on past a home folder that is a git project itself", async () => {
    const home = newHome();
    project(home, ".");
    project(home, "code/billing");

    const found = await findProjectFolders(portsFor(home));

    expect(found.folders.map((each) => each.path)).toEqual(["~/code/billing"]);
  });

  it.skipIf(ON_WINDOWS)(
    "names the folders macOS keeps Atlas out of and looks in none of them",
    async () => {
      const home = newHome();
      project(home, "Documents/GitHub/notes");
      project(home, "Downloads/demo");
      project(home, "Desktop/talk");
      const opened: GuardedFolder[] = [];
      const access: ProjectFolderPorts["access"] = async (folder) => {
        opened.push(folder);
        return folder === "desktop" ? "allowed" : "needs_permission";
      };

      const found = await findProjectFolders(portsFor(home, { access }));

      expect(found.folders.map((each) => each.path)).toEqual(["~/Desktop/talk"]);
      expect(found.not_allowed).toEqual(["documents", "downloads"]);
      expect(opened.sort()).toEqual(["desktop", "documents", "downloads"]);
    },
  );
});

describe("the walk's limits", () => {
  it.skipIf(ON_WINDOWS)("finds a project five folders down, and none deeper", async () => {
    const home = newHome();
    project(home, "a/b/c/d/five");
    project(home, "a/b/c/d/e/six");

    const found = await findProjectFolders(portsFor(home));

    expect(found.folders.map((each) => each.path)).toEqual(["~/a/b/c/d/five"]);
    expect(found.cut).toBe(false);
  });

  it.skipIf(ON_WINDOWS)("gives at most 200, nearest first, and says it was cut", async () => {
    const home = newHome();
    project(home, "near");
    for (let each = 0; each < 210; each += 1) {
      project(home, `code/p${String(each).padStart(3, "0")}`);
    }

    const found = await findProjectFolders(portsFor(home));

    expect(found.folders).toHaveLength(200);
    expect(found.folders[0]?.path).toBe("~/near");
    expect(found.cut).toBe(true);
  });

  it("stops at its time and says it was cut", async () => {
    const home = newHome();
    for (const folder of ["a", "b", "c", "d", "e", "f"]) project(home, `${folder}/inner/project`);
    let clock = 0;
    const now = () => (clock += 1_000);

    const found = await findProjectFolders(portsFor(home, { now }));

    expect(found.cut).toBe(true);
    expect(found.folders).toEqual([]);
  });
});

describe("the ask", () => {
  it.skipIf(ON_WINDOWS)(
    "is answered under Commands, and refused while Commands is off",
    async () => {
      const home = newHome();
      project(home, "code/billing");
      const handlers = projectFolders(portsFor(home));
      const ask: DeviceAsk = { type: "ask", id: "1", method: "coding.projects", params: {} };

      const answered = await answerer(() => ["mac_commands"], handlers)(ask);
      const refused = await answerer(() => ["mac_files"], handlers)(ask).catch((error) => error);

      expect(answered).toMatchObject({ folders: [{ path: "~/code/billing" }] });
      expect(refused).toBeInstanceOf(DeviceRefused);
      expect(refused).toMatchObject({ code: "switched_off" });
    },
  );
});
