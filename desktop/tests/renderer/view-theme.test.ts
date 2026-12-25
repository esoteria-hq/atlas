// What a view is told.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { answer } from "../../src/renderer/app/cards/mcp-app-host";
import { CARD_MOST, contextChange, hostContext } from "../../src/renderer/app/views/host-context";

const renderer = join(__dirname, "../../src/renderer");
const css = readFileSync(join(renderer, "app/main-window.css"), "utf8");

const tokens = new Map<string, string>();
for (const [, name = "", value = ""] of css.matchAll(/^\s*(--[\w-]+):\s*([^;]+);/gm))
  if (!tokens.has(name)) tokens.set(name, value.replace(/\s+/g, " ").trim());

describe("what a view is told to wear", () => {});

describe("the host context", () => {
  it("tells a view everything about where it is, in a card capped at 420", () => {
    const context = hostContext("inline", { width: 612.4, height: 233 }, {});
    expect(context).toMatchObject({
      theme: "light",
      displayMode: "inline",
      availableDisplayModes: ["inline", "fullscreen"],
      containerDimensions: { width: 612, maxHeight: CARD_MOST },
      platform: "desktop",
      deviceCapabilities: { touch: false, hover: true },
      safeAreaInsets: { top: 0, right: 0, bottom: 0, left: 0 },
    });
    expect(context.userAgent).toMatch(/^atlas-desktop\/\d/);
    expect(context.locale).toBe(navigator.language);
    expect(context.timeZone).toBeTruthy();
    expect(context.availableDisplayModes).not.toContain("pip");
    expect(hostContext("fullscreen", { width: 500, height: 700 }, {}).containerDimensions).toEqual({
      width: 500,
      height: 700,
    });
  });

  it("says only what changed", () => {
    const was = { mode: "inline" as const, box: { width: 600, height: 200 } };
    expect(contextChange(was, was)).toBeNull();
    expect(contextChange(was, { ...was, box: { width: 480, height: 200 } })).toEqual({
      containerDimensions: { width: 480, maxHeight: CARD_MOST },
    });
    expect(contextChange(was, { mode: "fullscreen", box: { width: 700, height: 640 } })).toEqual({
      displayMode: "fullscreen",
      containerDimensions: { width: 700, height: 640 },
    });
  });

  it("is what ui/initialize answers", () => {
    const [, said] = answer(
      { jsonrpc: "2.0", id: 1, method: "ui/initialize", params: {} },
      {
        card: { tool_input: {}, tool_result: {} },
        clicked: false,
        version: "1.0.0",
        mode: "inline",
        box: { width: 600, height: 200 },
        variables: { "--font-sans": "system-ui" },
      },
    );
    expect(said).toMatchObject({
      kind: "respond",
      result: {
        hostContext: {
          platform: "desktop",
          containerDimensions: { width: 600, maxHeight: 420 },
          styles: { variables: { "--font-sans": "system-ui" } },
        },
      },
    });
  });
});

const filesUnder = (dir: string): string[] =>
  readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? filesUnder(path) : /\.tsx?$/.test(name) ? [path] : [];
  });

describe("no other app's view reaches the pill", () => {
  it("nothing in the views imports the capsule, and the capsule imports no view", () => {
    const views = [
      ...filesUnder(join(renderer, "app/views")),
      join(renderer, "app/cards/mcp-app-host.ts"),
    ];
    for (const file of views) {
      const text = readFileSync(file, "utf8");
      expect(text, file).not.toMatch(/from\s+"[^"]*capsule[^"]*"/);
      expect(text, file).not.toContain("capsule.show");
    }
    for (const file of filesUnder(join(renderer, "app/capsule"))) {
      const text = readFileSync(file, "utf8");
      expect(text, file).not.toMatch(/from\s+"[^"]*\/views\/[^"]*"/);
      expect(text, file).not.toMatch(/mcp-app-host|McpAppCard/);
      expect(text, file).not.toMatch(/<iframe/);
      expect(text, file).not.toMatch(/src=\{?["'`]https?:/);
    }
  });
});

describe("Needs you holds no view", () => {});
