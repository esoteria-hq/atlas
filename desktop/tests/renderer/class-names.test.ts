// cn: a later class wins over an earlier one of the same kind, and the theme's own sizes, corners
// and shadows count as their kind, so a size beside a colour is never dropped.
import { describe, expect, it } from "vitest";
import { cn } from "../../src/renderer/lib/utils";

describe("joining class names", () => {
  it("keeps a theme text size beside a text colour", () => {
    expect(cn("text-faint text-ink-3")).toBe("text-faint text-ink-3");
    expect(cn("text-meta", "text-ink-2")).toBe("text-meta text-ink-2");
    expect(cn("text-lead text-ink-3")).toBe("text-lead text-ink-3");
    expect(cn("text-page max-[760px]:text-page-narrow", "text-ink")).toBe(
      "text-page max-[760px]:text-page-narrow text-ink",
    );
  });

  it("lets a later theme size win over an earlier one", () => {
    expect(cn("text-meta", "text-faint")).toBe("text-faint");
    expect(cn("rounded-paper", "rounded-paper-2")).toBe("rounded-paper-2");
    expect(cn("rounded-inset", "rounded-sheet")).toBe("rounded-sheet");
    expect(cn("rounded-sheet", "rounded-none")).toBe("rounded-none");
    expect(cn("shadow-lift", "shadow-pop")).toBe("shadow-pop");
    expect(cn("text-body", "text-lead")).toBe("text-lead");
    expect(cn("p-4", "p-sheet")).toBe("p-sheet");
    expect(cn("px-sheet", "px-2")).toBe("px-2");
  });
});
