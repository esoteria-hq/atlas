// No animation in the window runs forever except while Atlas is doing something that moment.
import { readdirSync, readFileSync } from "node:fs";
import { join, sep } from "node:path";
import { describe, expect, it } from "vitest";

const SRC = join(import.meta.dirname, "../src");

const WHILE_WORKING: Record<string, { why: string; only?: RegExp }> = {
  "wave-waking": { why: "the mic opening, about a second" },
  "sheet-dot": { why: "Compose writing, seconds" },
  prints: {
    why: "the next dots of Atlas's mark while a step or its thinking goes on",
    only: /^\.work-mark \[data-dot="next"\]$/,
  },
  joining: {
    why: "a teammate being added, until the engine answers",
    only: /^\.teammate-portrait\[data-joining\] \[data-lace\]$/,
  },
  "line-goes": {
    why: "an update going in, or a new Atlas being built, about a minute: how far along isn't known",
    only: /^\.line\[data-goes\] > i$/,
  },
  "sheet-breathe": { why: "Compose's step going, seconds" },
};

const CLASSES_WHILE_WORKING: Record<string, string> = {
  "renderer/app/screen/BrowserStatusPill.tsx":
    "the browser status dot while Atlas's step in its browser runs, and 2.5 s after",
  "renderer/app/session/CloudComputerEntry.tsx":
    "the entry's dot while Atlas's step on the cloud computer runs, and 2.5 s after",
  "renderer/app/session/CodeStepCards.tsx":
    "the step spinner while Atlas's code tool step is running",
  "renderer/app/rolodex/RolodexPage.tsx": "the Rolodex's rows while they load",
  "renderer/app/teammates/RailTeam.tsx":
    "the teammate's working spinner or live voice dot while that teammate is actively running or on a live voice chat",
  "renderer/app/teammates/TeammateAvatar.tsx":
    "the teammate's working dot while that teammate is actively running",
  "renderer/app/voice/VoiceCallDock.tsx":
    "the live voice dot in the active voice bar while unmuted on a live voice chat",
};

const FIX =
  "plays forever: give it an iteration count (a few breaths, then the look it rests in), or, " +
  "only if it shows just while Atlas is doing something that moment, add it to WHILE_WORKING " +
  "with why";

/** The source's files whose names match `extension`, each named from src/ with `/`. */
const files = (extension: RegExp) =>
  readdirSync(SRC, { recursive: true, encoding: "utf8" })
    .filter((file) => extension.test(file))
    .map((file) => file.split(sep).join("/"));

function neverEnding(): { file: string; keyframes: string; selectors: string[] }[] {
  return files(/\.css$/).flatMap((file) => {
    const css = readFileSync(join(SRC, file), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    return [...css.matchAll(/animation:\s*([\w-]+)[^;]*\binfinite\b/g)].map((match) => {
      const open = css.lastIndexOf("{", match.index);
      const start = Math.max(css.lastIndexOf("}", open), css.lastIndexOf("{", open - 1)) + 1;
      const selectors = css
        .slice(start, open)
        .split(",")
        .map((selector) => selector.trim());
      return { file, keyframes: match[1] ?? "", selectors };
    });
  });
}

describe("motion in the window", () => {
  it("has no CSS animation that runs forever but while Atlas works", () => {
    const refused = neverEnding().flatMap(({ file, keyframes, selectors }) => {
      const kept = WHILE_WORKING[keyframes];
      const only = kept?.only;
      if (kept && (!only || selectors.every((selector) => only.test(selector)))) return [];
      return [`${file}: ${keyframes} on ${selectors.join(", ")} ${FIX}`];
    });
    expect(refused).toEqual([]);
  });

  it("has no Tailwind animation that runs forever but while Atlas works", () => {
    const refused = files(/\.tsx?$/).flatMap((file) =>
      /\banimate-(spin|pulse|ping|bounce)\b/.test(readFileSync(join(SRC, file), "utf8")) &&
      !CLASSES_WHILE_WORKING[file]
        ? [`${file}: a Tailwind animate- class ${FIX}`]
        : [],
    );
    expect(refused).toEqual([]);
  });
});
