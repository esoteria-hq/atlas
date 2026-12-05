// cn: a later class wins over an earlier one of the same kind, and the theme's own sizes, corners
// and shadows count as their kind, so a size beside a colour is never dropped.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { cn } from "../../src/renderer/lib/utils";

const THEME = readFileSync(
  join(__dirname, "..", "..", "src", "renderer", "app", "main-window.css"),
  "utf8",
);

/** Each kind cn() is taught, as `--<kind>-<name>` in the theme, its class prefix, and a class of
 * that kind that replaces any other: a theme token tailwind-merge doesn't know survives it. */
const KINDS = [
  ["text", "text", "text-xs"],
  ["radius", "rounded", "rounded-none"],
  ["shadow", "shadow", "shadow-none"],
  ["spacing", "p", "p-2"],
] as const;

/** Every token of `kind` the theme's @theme blocks name (`hero` of `--text-hero`, never a
 * modifier such as `--text-hero--line-height`). */
function tokens(kind: string): string[] {
  const blocks = [...THEME.matchAll(/@theme[^{]*\{([\s\S]*?)\n\}/g)].map((match) => match[1] ?? "");
  const names = blocks.flatMap((block) =>
    [...block.matchAll(new RegExp(`^\\s*--${kind}-([a-z0-9-]+):`, "gm"))]
      .map((match) => match[1] ?? "")
      .filter((name) => !name.includes("--")),
  );
  return [...new Set(names)];
}

describe("joining class names", () => {
  it("keeps a theme text size beside a text colour", () => {
    expect(cn("text-faint text-ink-3")).toBe("text-faint text-ink-3");
    expect(cn("text-meta", "text-ink-2")).toBe("text-meta text-ink-2");
    expect(cn("text-lead text-ink-3")).toBe("text-lead text-ink-3");
    expect(cn("text-page max-[760px]:text-page-narrow", "text-ink")).toBe(
      "text-page max-[760px]:text-page-narrow text-ink",
    );
  });

  it("keeps a theme shadow beside a shadow colour", () => {
    expect(cn("shadow-sheet", "shadow-hair")).toBe("shadow-sheet shadow-hair");
  });

  it("lets a later theme size win over an earlier one", () => {
    expect(cn("text-meta", "text-faint")).toBe("text-faint");
    expect(cn("rounded-paper", "rounded-paper-2")).toBe("rounded-paper-2");
    expect(cn("rounded-inset", "rounded-sheet")).toBe("rounded-sheet");
    expect(cn("rounded-sheet", "rounded-none")).toBe("rounded-none");
    expect(cn("shadow-lift", "shadow-pop")).toBe("shadow-pop");
    expect(cn("shadow-card", "shadow-none")).toBe("shadow-none");
    expect(cn("text-body", "text-lead")).toBe("text-lead");
    expect(cn("p-4", "p-sheet")).toBe("p-sheet");
    expect(cn("px-sheet", "px-2")).toBe("px-2");
  });

  it.each(KINDS)("knows every --%s-* token app/main-window.css names", (kind, prefix, plain) => {
    const found = tokens(kind);
    expect(found.length).toBeGreaterThan(0);
    const unknown = found.filter((name) => cn(`${prefix}-${name}`, plain) !== plain);
    expect(
      unknown,
      `add each to the ${kind} list in extendTailwindMerge (src/renderer/lib/utils.ts), or ` +
        "tailwind-merge takes it for a colour or a class it doesn't know",
    ).toEqual([]);
  });
});
