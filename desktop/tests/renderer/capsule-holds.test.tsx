// While the capsule holds the words over Atlas's window (questions stand there), the window prints
// no say line and no page cue, because a word said then goes to the capsule (FIX-SPEC-PILL-2
// P-R199 c). Main tells the page; the page marks its root; one rule hides the say lines with
// `visibility: hidden`, so nothing moves. The window's light and keys are untouched.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { composeEdge } from "../../src/preload/edges/compose";
import { followCapsuleHolds } from "../../src/renderer/app/shell/use-heard";

const css = readFileSync(
  join(__dirname, "../../src/renderer/components/ui/paper.css"),
  "utf8",
).replace(/\/\*[\s\S]*?\*\//g, "");

describe("the window while the capsule holds the words (P-R199 c)", () => {
  it("marks the page's root while main says the capsule holds them, and clears it after", () => {
    let tell: (on: boolean) => void = () => undefined;
    const stop = followCapsuleHolds({
      onCapsuleHolds: (listener) => {
        tell = listener;
        return () => undefined;
      },
    });
    tell(true);
    const on = document.documentElement.hasAttribute("data-capsule-holds");
    tell(false);
    const off = document.documentElement.hasAttribute("data-capsule-holds");
    tell(true);
    stop();

    expect([on, off]).toEqual([true, false]);
    expect(document.documentElement.hasAttribute("data-capsule-holds")).toBe(false);
  });

  it("one rule hides the card's say line and the page's cue, and moves nothing", () => {
    const rule = [...css.matchAll(/([^{};]+)\{([^{}]*)\}/g)].find(([, selector = ""]) =>
      selector.includes("[data-capsule-holds]"),
    );
    expect(rule?.[1]).toMatch(/\[data-card-say\]/);
    expect(rule?.[1]).toMatch(/\[data-say-lead\]/);
    expect(rule?.[2]?.trim()).toBe("visibility: hidden;");
  });

  it("the bridge hears main's message", () => {
    expect(composeEdge.part.onCapsuleHolds).toEqual({
      kind: "event",
      channel: "compose:capsule-holds",
    });
  });
});
