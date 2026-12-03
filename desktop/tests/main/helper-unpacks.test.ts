// The packaged Windows helper unpacks itself at its first start (AtlasHelper.csproj). It unpacks
// into the app's own folder, which an update or uninstall replaces, never .NET's default
// %TEMP%\.net, where each build's copy stayed after the app was gone (the clean-PC run).
import { describe, expect, it, vi } from "vitest";

vi.mock("electron", () => ({ app: { isPackaged: true, getAppPath: () => "/dev/desktop" } }));

const { helperUnpacksTo } = await import("../../src/main/helper");

const resources = "C:\\Users\\ana\\AppData\\Local\\Programs\\Atlas\\resources";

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
});
