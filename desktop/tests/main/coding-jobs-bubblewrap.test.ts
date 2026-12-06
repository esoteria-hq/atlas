// Whether a coding job on Linux can have its box: the system's bubblewrap, found and test-started
// once, or a refusal that says how to install it or what the system refused
// (docs/adr/2026-12-05-a-coding-job-on-linux-is-boxed-by-bubblewrap.md).
import { describe, expect, it } from "vitest";
import { bubblewrap, type BubblewrapPorts } from "../../src/main/coding-jobs/bubblewrap";

const UBUNTU = 'NAME="Ubuntu"\nID=ubuntu\nID_LIKE=debian\nVERSION_ID="24.04"\n';

function computer({
  installed = ["/usr/bin/bwrap"],
  path = "/usr/local/bin:/usr/bin:/bin",
  osRelease = UBUNTU,
  said = [] as (string | null)[],
}: {
  installed?: string[];
  path?: string;
  osRelease?: string | null;
  said?: (string | null)[];
} = {}) {
  const started: string[] = [];
  const ports: BubblewrapPorts = {
    exists: (file) => installed.includes(file),
    path,
    start: (bwrap) => {
      started.push(bwrap);
      return said.shift() ?? null;
    },
    osRelease: () => osRelease,
  };
  return { ready: bubblewrap(ports), started };
}

describe("bubblewrap for a coding job on Linux", () => {
  it("is the system's, test-started once and then trusted", () => {
    const { ready, started } = computer({ installed: ["/usr/bin/bwrap", "/usr/local/bin/bwrap"] });

    expect(ready()).toEqual({ bwrap: "/usr/bin/bwrap" });
    expect(ready()).toEqual({ bwrap: "/usr/bin/bwrap" });
    expect(started).toEqual(["/usr/bin/bwrap"]);
  });

  it("is /bin's where /usr/bin has none", () => {
    const { ready } = computer({ installed: ["/bin/bwrap"] });

    expect(ready()).toEqual({ bwrap: "/bin/bwrap" });
  });

  it("is never one found on the PATH, which the user's own programs could put first", () => {
    const { ready, started } = computer({
      installed: ["/home/dana/.local/bin/bwrap", "/usr/local/bin/bwrap"],
      path: "/home/dana/.local/bin:/usr/local/bin:/usr/bin:/bin",
    });

    expect(ready()).toEqual({
      refused:
        "Coding jobs on Linux run inside bubblewrap, which isn't installed on this computer, so the job didn't start. Install it with `sudo apt install bubblewrap`, then try again.",
    });
    expect(started).toEqual([]);
  });

  it.each([
    [UBUNTU, "sudo apt install bubblewrap"],
    ["ID=fedora\n", "sudo dnf install bubblewrap"],
    ['ID="rocky"\nID_LIKE="rhel centos fedora"\n', "sudo dnf install bubblewrap"],
    ["ID=arch\n", "sudo pacman -S bubblewrap"],
    ["ID=endeavouros\nID_LIKE=arch\n", "sudo pacman -S bubblewrap"],
    ['ID="opensuse-tumbleweed"\nID_LIKE="opensuse suse"\n', "sudo zypper install bubblewrap"],
    ['ID=linuxmint\nID_LIKE="ubuntu debian"\n', "sudo apt install bubblewrap"],
  ])("when missing, refuses the job naming the install command for %j", (osRelease, command) => {
    const { ready, started } = computer({ installed: [], osRelease });

    expect(ready()).toEqual({
      refused: `Coding jobs on Linux run inside bubblewrap, which isn't installed on this computer, so the job didn't start. Install it with \`${command}\`, then try again.`,
    });
    expect(started).toEqual([]);
  });

  it("when missing on a Linux it doesn't know, says to install it with the package manager", () => {
    for (const osRelease of ["ID=gentoo\n", null]) {
      expect(computer({ installed: [], osRelease }).ready()).toEqual({
        refused:
          "Coding jobs on Linux run inside bubblewrap, which isn't installed on this computer, so the job didn't start. Install bubblewrap with your package manager, then try again.",
      });
    }
  });

  it("when the system won't let it start a box, says what the system said, and tries again next time", () => {
    const { ready, started } = computer({
      said: ["bwrap: setting up uid map: Permission denied\n"],
    });

    expect(ready()).toEqual({
      refused:
        "This computer has bubblewrap, but the system wouldn't let it make the box a coding job runs in (bwrap: setting up uid map: Permission denied), so the job didn't start.",
    });
    expect(ready()).toEqual({ bwrap: "/usr/bin/bwrap" });
    expect(started).toEqual(["/usr/bin/bwrap", "/usr/bin/bwrap"]);
  });
});
