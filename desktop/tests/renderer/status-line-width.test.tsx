// A page's status line read only by screen readers (`sr-only`) is 1px wide, whatever page holds it.
// jsdom has no layout, so this reads the main window's real stylesheet for the classes on the page.
import { readFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { screen } from "@testing-library/react";
import { compile } from "tailwindcss";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FakeDocuments } from "./fake-documents";
import { openMainWindow, railTo } from "./open-main-window";

const NOW = new Date(2026, 9, 9, 9, 30);
const DESKTOP = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const STYLES = resolve(DESKTOP, "src/renderer/app/main-window.css");

async function builtStyles(): Promise<string> {
  const load = async (id: string, base: string) => {
    const path =
      id === "tailwindcss"
        ? resolve(DESKTOP, "node_modules/tailwindcss/index.css")
        : resolve(base, id.endsWith(".css") ? id : `${id}.css`);
    return { path, base: dirname(path), content: await readFile(path, "utf8") };
  };
  const compiler = await compile(await readFile(STYLES, "utf8"), {
    base: dirname(STYLES),
    loadStylesheet: load,
  });
  const classes = new Set<string>();
  for (const el of document.body.querySelectorAll("[class]"))
    for (const name of (el.getAttribute("class") ?? "").split(/\s+/)) if (name) classes.add(name);
  return compiler.build([...classes]);
}

/**
 * jsdom's selector engine misreads Tailwind's escaped class names, so every class is renamed to a
 * plain one first.
 */
function widthsOf(els: readonly Element[], css: string): string[][] {
  const names = plainClasses();
  const style = document.createElement("style");
  style.textContent = css;
  document.head.append(style);
  const widths = els.map((): string[] => []);
  const walk = (rules: CSSRuleList) => {
    for (const rule of rules) {
      if (rule instanceof CSSStyleRule) {
        const width = rule.style.getPropertyValue("width");
        const selector = plainSelector(rule.selectorText, names);
        els.forEach((el, i) => {
          if (width && matches(el, selector)) widths[i]?.push(width);
        });
      }
      if ("cssRules" in rule) walk((rule as CSSGroupingRule).cssRules);
    }
  };
  if (style.sheet) walk(style.sheet.cssRules);
  style.remove();
  return widths;
}

function plainClasses(): Map<string, string> {
  const names = new Map<string, string>();
  for (const el of document.querySelectorAll("[class]")) {
    const plain = (el.getAttribute("class") ?? "")
      .split(/\s+/)
      .filter(Boolean)
      .map((name) => {
        const plain = names.get(name) ?? `c${names.size}`;
        names.set(name, plain);
        return plain;
      });
    el.setAttribute("class", plain.join(" "));
  }
  return names;
}

const ESCAPED_CLASS = /\.((?:\\[0-9a-fA-F]{1,6} ?|\\[^0-9a-fA-F]|[\w-])+)/g;
const ESCAPE = /\\([0-9a-fA-F]{1,6}) ?|\\(.)/g;

function plainSelector(selector: string, names: Map<string, string>): string {
  return selector.replace(ESCAPED_CLASS, (_all, escaped: string) => {
    const name = escaped.replace(ESCAPE, (_e, hex?: string, char?: string) =>
      hex ? String.fromCodePoint(parseInt(hex, 16)) : (char ?? ""),
    );
    return `.${names.get(name) ?? "not-on-the-page"}`;
  });
}

function matches(el: Element, selector: string): boolean {
  try {
    return el.matches(selector);
  } catch {
    return false;
  }
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

it.each([["Documents"], ["Calendar"]])(
  "%s's screen-reader status line stays 1px wide",
  async (page) => {
    const documents = new FakeDocuments(
      [{ id: "brief", kind: "morning", title: "Your Friday brief" }],
      NOW,
    );
    const { user } = await openMainWindow({ sources: documents.sources });
    if (page === "Calendar") await railTo(user, "Calendar");
    else {
      await user.keyboard("{Meta>}k{/Meta}");
      await user.type(screen.getByRole("combobox", { name: "Search" }), "Documents");
      await user.keyboard("{Enter}");
    }
    await screen.findByRole("heading", { level: 1, name: new RegExp(page) });
    const lines = screen.getAllByRole("status").filter((el) => el.classList.contains("sr-only"));
    expect(lines.length).toBeGreaterThan(0);

    const css = await builtStyles();
    const lineWidths = widthsOf(lines, css);
    expect(lineWidths).toEqual(lines.map(() => ["1px"]));
  },
);
