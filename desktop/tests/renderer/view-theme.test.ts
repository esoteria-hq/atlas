// What a view is told (FIX-SPEC-R6 S27): every style variable the spec names, read from the
// window's own tokens; the whole host context; and never a book colour, Atlas's working colour,
// vermilion or the brand face. And no view ever reaches the capsule (moved from FIX-SPEC-PILL P23).
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { answer } from "../../src/renderer/app/cards/mcp-app-host";
import { CARD_MOST, contextChange, hostContext } from "../../src/renderer/app/views/host-context";
import { STYLE_VARIABLE_KEYS, viewTheme } from "../../src/renderer/app/views/view-theme";

const renderer = join(__dirname, "../../src/renderer");
const css = readFileSync(join(renderer, "app/main-window.css"), "utf8");

/** The window's tokens as main-window.css defines them, with var() read through. */
const tokens = new Map<string, string>();
for (const [, name = "", value = ""] of css.matchAll(/^\s*(--[\w-]+):\s*([^;]+);/gm))
  if (!tokens.has(name)) tokens.set(name, value.replace(/\s+/g, " ").trim());
const read = (name: string, depth = 0): string =>
  (tokens.get(name) ?? "").replace(/var\((--[\w-]+)\)/g, (_, inner: string) =>
    depth > 4 ? "" : read(inner, depth + 1),
  );

// The spec's list, copied from SEP-1865 (refs-akash/interactive-connectors-2026-11-10/
// spec-sources/apps-draft.mdx, McpUiStyleVariableKey, as kept on 2026-11-10).
const SPEC_NAMES =
  `--color-background-primary --color-background-secondary --color-background-tertiary
--color-background-inverse --color-background-ghost --color-background-info --color-background-danger
--color-background-success --color-background-warning --color-background-disabled --color-text-primary
--color-text-secondary --color-text-tertiary --color-text-inverse --color-text-info --color-text-danger
--color-text-success --color-text-warning --color-text-disabled --color-text-ghost --color-border-primary
--color-border-secondary --color-border-tertiary --color-border-inverse --color-border-ghost
--color-border-info --color-border-danger --color-border-success --color-border-warning
--color-border-disabled --color-ring-primary --color-ring-secondary --color-ring-inverse --color-ring-info
--color-ring-danger --color-ring-success --color-ring-warning --font-sans --font-mono --font-weight-normal
--font-weight-medium --font-weight-semibold --font-weight-bold --font-text-xs-size --font-text-sm-size
--font-text-md-size --font-text-lg-size --font-heading-xs-size --font-heading-sm-size
--font-heading-md-size --font-heading-lg-size --font-heading-xl-size --font-heading-2xl-size
--font-heading-3xl-size --font-text-xs-line-height --font-text-sm-line-height --font-text-md-line-height
--font-text-lg-line-height --font-heading-xs-line-height --font-heading-sm-line-height
--font-heading-md-line-height --font-heading-lg-line-height --font-heading-xl-line-height
--font-heading-2xl-line-height --font-heading-3xl-line-height --border-radius-xs --border-radius-sm
--border-radius-md --border-radius-lg --border-radius-xl --border-radius-full --border-width-regular
--shadow-hairline --shadow-sm --shadow-md --shadow-lg`.split(/\s+/);

const BANNED_TOKENS = ["--color-grow", "--color-save", "--color-work", "--color-done"];

describe("what a view is told to wear", () => {
  it("names every variable the spec lists, each with a value from the window's tokens", () => {
    expect([...STYLE_VARIABLE_KEYS]).toEqual(SPEC_NAMES);
    const theme = viewTheme(read);
    for (const name of SPEC_NAMES) expect(theme[name as keyof typeof theme], name).toBeTruthy();
    expect(theme["--color-background-primary"]).toBe(read("--color-paper-2"));
    expect(theme["--color-text-primary"]).toBe(read("--color-ink"));
    // Danger is the warning colour; warning is a caution, the second ink with no hue (Fable
    // 2026-11-13).
    expect(theme["--color-text-danger"]).toBe(read("--color-warn"));
    expect(theme["--color-background-danger"]).toBe(read("--color-warn-soft"));
    for (const part of ["text", "border", "ring"] as const)
      expect(theme[`--color-${part}-warning`]).toBe(read("--color-ink-2"));
    expect(theme["--color-background-warning"]).toBe(read("--color-paper-3"));
    expect(theme["--shadow-hairline"]).toBe(read("--shadow-line"));
    expect(Object.values(theme).join(" ")).not.toContain("light-dark(");
  });

  it("never hands a view a book colour, Atlas's working colour, vermilion or the brand face", () => {
    const sent = JSON.stringify(
      hostContext("inline", { width: 600, height: 300 }, viewTheme(read)),
    );
    for (const banned of BANNED_TOKENS) expect(sent).not.toContain(banned);
    // Their own values too. Done's two are aliases of ink and paper (var()), which a view may wear.
    const values = [...tokens.entries()]
      .filter(
        ([name, value]) =>
          BANNED_TOKENS.some((each) => name.startsWith(each)) && !value.startsWith("var("),
      )
      .map(([name]) => read(name).toLowerCase());
    expect(values.length).toBeGreaterThan(4);
    for (const value of values) expect(sent.toLowerCase()).not.toContain(value);
    expect(sent.toLowerCase()).not.toContain(read("--color-rec").toLowerCase());
    expect(sent).not.toMatch(/satoshi/i);
    expect(sent).not.toContain('"fonts"');
  });
});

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
      // No frame and no picture from the web is ever drawn in the capsule.
      expect(text, file).not.toMatch(/<iframe/);
      expect(text, file).not.toMatch(/src=\{?["'`]https?:/);
    }
  });
});

describe("Needs you holds no view", () => {
  it("nothing under Needs you or the approvals draws a view's card or frame", () => {
    for (const dir of ["app/needs", "app/approvals", "app/home"])
      for (const file of filesUnder(join(renderer, dir))) {
        const text = readFileSync(file, "utf8");
        expect(text, file).not.toMatch(/views\/ViewCard|McpAppCard|mcp-app-host|AskedCards/);
      }
  });
});
