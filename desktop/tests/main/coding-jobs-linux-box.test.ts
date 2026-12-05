// A coding job's box on Linux as bubblewrap's arguments, checked on any computer: the home folder
// hidden but for what the job needs, and the system's shared places hidden too
// (docs/adr/2026-12-05-a-coding-job-on-linux-is-boxed-by-bubblewrap.md). What bubblewrap does
// with them is proven on Linux by coding-jobs-linux-box-real.test.ts.
import { describe, expect, it } from "vitest";
import type { MacCodingAgent } from "../../src/contract/generated";
import type { ProjectGit } from "../../src/main/coding-jobs/box";
import { type Look, linuxBoxArgs } from "../../src/main/coding-jobs/linux-box";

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
  const allFolders = new Set([...system, ...folders]);
  const allFiles = new Set(["/run/systemd/resolve/stub-resolv.conf", ...files]);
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
 * `write <from>`, `read-only` (made read-only where it is). The later at a place wins. */
function mounts(args: string[]): [string, string][] {
  const shown: [string, string][] = [];
  for (let at = 0; at < args.length; at += 1) {
    const flag = args[at];
    if (flag === "--tmpfs") shown.push([args[++at] ?? "", "empty"]);
    else if (flag === "--ro-bind") shown.push([args[at + 2] ?? "", `read ${args[(at += 2) - 1]}`]);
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
});
