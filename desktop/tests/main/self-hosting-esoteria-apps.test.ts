// The installer the app runs is given the IDs of Esoteria's desktop apps the build carries
// (esoteria-apps.json, main/self-hosting/esoteria-apps.ts), each only when the build has it, so it
// keeps them in the profile's key file. A stand-in installer (a shell script on a Mac or Linux, a
// PowerShell script on a PC) writes down what it was given.
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { SetUp } from "../../src/shared/self-hosting";
import { readEsoteriaApps } from "../../src/main/self-hosting/esoteria-apps";
import { installer, type Installer } from "../../src/main/self-hosting/installer";

const NAMES = [
  "GOOGLE_DESKTOP_CLIENT_ID",
  "GOOGLE_DESKTOP_CLIENT_SECRET",
  "MS_DESKTOP_CLIENT_ID",
  "SLACK_DESKTOP_CLIENT_ID",
  "LINEAR_DESKTOP_CLIENT_ID",
  "ATLAS_GITHUB_DESKTOP_CLIENT_ID",
];
const NOT_GIVEN = "(not given)";
const ON_A_PC = process.platform === "win32";

const folders: string[] = [];
const activeInstallers: Installer[] = [];
const activeRuns: Promise<SetUp>[] = [];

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
  const installers = activeInstallers.splice(0);
  const runs = activeRuns.splice(0);
  if (runs.length > 0) {
    for (const each of installers) each.stopAll();
    await new Promise((resolve) => setImmediate(resolve));
    for (const each of installers) each.stopAll();
    await settleRuns(runs, ON_A_PC ? 5_000 : 2_000);
  } else {
    for (const each of installers) each.stopAll();
  }
  await removeFolders(folders.splice(0));
});

async function installerGiven(resource: string | null) {
  const folder = mkdtempSync(join(tmpdir(), "atlas-esoteria-apps-"));
  folders.push(folder);
  const file = join(folder, "esoteria-apps.json");
  if (resource !== null) writeFileSync(file, resource);
  const said = join(folder, "said");
  const script = join(folder, ON_A_PC ? "install.ps1" : "install.sh");
  writeFileSync(
    script,
    NAMES.map((name) =>
      ON_A_PC
        ? `[IO.File]::AppendAllText('${said}', $(if ($null -eq $env:${name}) { '${NOT_GIVEN}' } else { $env:${name} }) + "\`n"); [Console]::Out.WriteLine("note\t${name}")`
        : `printf '%s\\n' "\${${name}-${NOT_GIVEN}}" >> '${said}'; echo "note\t${name}"`,
    ).join("\n"),
  );
  // A PC's own whole environment, which Windows PowerShell needs to start, but none of the names.
  const own = Object.entries(process.env).filter(([name]) => !NAMES.includes(name));
  const logged: string[] = [];
  const setUp = installer({
    script: () => script,
    environment: async () =>
      ON_A_PC
        ? { ...Object.fromEntries(own), ATLAS_HOME: folder }
        : { PATH: "/usr/bin:/bin", HOME: folder, ATLAS_HOME: folder },
    apps: readEsoteriaApps(file),
    log: (line) => logged.push(line),
  });
  activeInstallers.push(setUp);
  const running = setUp.run();
  activeRuns.push(running);
  expect(await running).toEqual({ phase: "done" });
  const lines = readFileSync(said, "utf8").trimEnd().split("\n");
  return {
    given: Object.fromEntries(NAMES.map((name, at) => [name, lines[at]])),
    logged,
  };
}

describe("Esoteria's desktop apps a build carries", () => {
  it("are given to the installer, each under its own name, and never logged", async () => {
    const { given, logged } = await installerGiven(
      JSON.stringify({
        GOOGLE_DESKTOP_CLIENT_ID: "made-up-google-id.apps.example",
        GOOGLE_DESKTOP_CLIENT_SECRET: "made-up-google-secret",
        MS_DESKTOP_CLIENT_ID: "made-up-microsoft-id",
        SLACK_DESKTOP_CLIENT_ID: "made-up-slack-id",
        LINEAR_DESKTOP_CLIENT_ID: "made-up-linear-id",
        ATLAS_GITHUB_DESKTOP_CLIENT_ID: "made-up-github-id",
      }),
    );

    expect(given).toEqual({
      GOOGLE_DESKTOP_CLIENT_ID: "made-up-google-id.apps.example",
      GOOGLE_DESKTOP_CLIENT_SECRET: "made-up-google-secret",
      MS_DESKTOP_CLIENT_ID: "made-up-microsoft-id",
      SLACK_DESKTOP_CLIENT_ID: "made-up-slack-id",
      LINEAR_DESKTOP_CLIENT_ID: "made-up-linear-id",
      ATLAS_GITHUB_DESKTOP_CLIENT_ID: "made-up-github-id",
    });
    expect(logged.join("\n")).not.toContain("made-up");
  });

  it("give the installer only the names the build has", async () => {
    const { given } = await installerGiven(
      JSON.stringify({
        MS_DESKTOP_CLIENT_ID: "made-up-microsoft-id",
        GOOGLE_DESKTOP_CLIENT_ID: "",
      }),
    );

    expect(given).toEqual({
      GOOGLE_DESKTOP_CLIENT_ID: NOT_GIVEN,
      GOOGLE_DESKTOP_CLIENT_SECRET: NOT_GIVEN,
      MS_DESKTOP_CLIENT_ID: "made-up-microsoft-id",
      SLACK_DESKTOP_CLIENT_ID: NOT_GIVEN,
      LINEAR_DESKTOP_CLIENT_ID: NOT_GIVEN,
      ATLAS_GITHUB_DESKTOP_CLIENT_ID: NOT_GIVEN,
    });
  });

  it.each([
    ["a build with none", "{}"],
    ["a build with no such file", null],
    ["a file that isn't JSON", "GOOGLE_DESKTOP_CLIENT_ID=made-up"],
    [
      "IDs that aren't words",
      JSON.stringify({
        GOOGLE_DESKTOP_CLIENT_ID: 42,
        MS_DESKTOP_CLIENT_ID: null,
      }),
    ],
    ["names it doesn't know", JSON.stringify({ PATH: "/made/up", ATLAS_HOME: "/made/up" })],
  ])("give the installer nothing from %s", async (_case, resource) => {
    const { given } = await installerGiven(resource);

    expect(given).toEqual(Object.fromEntries(NAMES.map((name) => [name, NOT_GIVEN])));
  });
});
