// The packaged Windows helper unpacks itself at its first start (AtlasHelper.csproj).
// Into the app's own folder, never .NET's default %TEMP%\.net, where each build's copy outlived the
// app.
import { afterEach, describe, expect, it, vi } from "vitest";

const spawned = vi.hoisted(() => [] as { env?: NodeJS.ProcessEnv }[]);

vi.mock("electron", () => ({ app: { isPackaged: false, getAppPath: () => "/dev/desktop" } }));
vi.mock("node:child_process", () => ({
  spawn: (_file: string, _args: string[], options: { env?: NodeJS.ProcessEnv }) => {
    spawned.push(options);
    return { stdin: null, stdout: null, on: () => undefined, kill: () => undefined };
  },
  execFile: vi.fn(),
}));

const { startHelper } = await import("../../src/main/helper");
const { helperEnvironment, helperUnpacksTo, unpackHelperAt } =
  await import("../../src/main/helper/unpacking");

const resources = "C:\\Users\\ana\\AppData\\Local\\Programs\\Atlas\\resources";
const UNPACKS = "DOTNET_BUNDLE_EXTRACT_BASE_DIR";

afterEach(() => {
  unpackHelperAt({});
  spawned.length = 0;
  vi.unstubAllGlobals();
});

describe("where the helper unpacks itself", () => {
  it("is the packaged Windows app's own folder", () => {
    expect(helperUnpacksTo("win32", true, resources)).toEqual({
      DOTNET_BUNDLE_EXTRACT_BASE_DIR: `${resources}\\helper`,
    });
  });

  it("is left alone where the helper isn't a bundle: development, and a Mac", () => {
    expect(helperUnpacksTo("win32", false, resources)).toEqual({});
    expect(helperUnpacksTo("darwin", true, "/Applications/Atlas.app/Contents/Resources")).toEqual(
      {},
    );
  });

  it("goes to each start of the helper, and into main's own environment never", () => {
    vi.stubGlobal("process", { ...process, platform: "win32" });
    unpackHelperAt(helperUnpacksTo("win32", true, resources));

    startHelper({ onKeyEvent: () => undefined });

    expect(spawned.map((options) => options.env?.[UNPACKS])).toEqual([`${resources}\\helper`]);
    expect(helperEnvironment()).toEqual({ ...process.env, [UNPACKS]: `${resources}\\helper` });
    expect(process.env[UNPACKS]).toBeUndefined();
  });
});
