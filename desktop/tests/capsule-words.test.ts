// The capsule's word budget.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import * as capsuleWords from "../src/main/compose/capsule-words";
import { NOTICES as COMPOSE } from "../src/main/compose/controller";
import { deliveryNotices } from "../src/main/dictate/deliver";
import { NOTICE_ACTS, NOTICES } from "../src/main/listening";
import { CARD_CHANGED } from "../src/shared/heard-words";
import { PLAN_WORDS } from "../src/shared/sign-in-verdict";

const SRC = join(__dirname, "../src");
const read = (path: string) =>
  readFileSync(join(SRC, path), "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/^\s*\/\/.*$/gm, "");

export function budgetWords(text: string): number {
  const slots = (text.match(/\$\{[^}]*\}/g) ?? []).length;
  const fixed = text.replace(/\$\{[^}]*\}/g, " ").match(/[\p{L}\p{N}][\p{L}\p{N}'’.,:%-]*/gu) ?? [];
  return fixed.length + 2 * slots;
}

function literals(code: string, pattern: RegExp): string[] {
  return [...code.matchAll(pattern)].map((match) => match[1] ?? "");
}

function pillLines(): string[] {
  const heard = read("renderer/app/shell/heard.ts");
  return [
    ...Object.values(NOTICES),
    ...Object.values(COMPOSE),
    capsuleWords.CANT_SEE,
    capsuleWords.RECONNECTING,
    capsuleWords.NOT_SET_UP.text,
    capsuleWords.SIGNED_OUT.text,
    capsuleWords.UNREACHABLE.text,
    ...Object.values(PLAN_WORDS).map((words) => words.compose),
    ...Object.values(deliveryNotices("⌘V")),
    ...literals(heard, /export const [A-Z_]+ = "([^"]+)";/g),
    ...literals(heard, /export const \w+ = \([^)]*\) => `([^`]+)`;/g),
    ...literals(heard, /refused\("([^"]+)"/g),
    ...literals(read("main/compose/drafted-card.ts"), /NEEDS_A_CLICK = "([^"]+)"/g),
    capsuleWords.WHICH,
    capsuleWords.lookingAt("${name}"),
  ];
}

function sheetLines(): string[] {
  const drafted = read("main/compose/drafted-card.ts");
  const recovery = read("main/dictate/recovery.ts");
  return [
    ...literals(drafted, /const [A-Z_]+ = "([^"]+)";/g),
    ...literals(drafted, /return `([^`]+)`;/g),
    ...literals(drafted, /`([^`]*(?:Heard|Setting it to|Set to|couldn't)[^`]*)`/g),
    ...literals(recovery, /line[^=]*= ?\n?\s*"([^"]+)"/g),
    ...literals(recovery, /show\(`([^`]+)`\)/g),
    ...literals(read("main/dictate/take.ts"), /notice: "([^"]+)"/g),
    CARD_CHANGED,
    capsuleWords.neverLooksAt("${name}"),
    capsuleWords.couldNotSee("${name}"),
    capsuleWords.PRIVATE_WINDOW,
    capsuleWords.COULD_NOT_SEE_SCREEN,
    capsuleWords.CANT_READ_WINDOWS,
    capsuleWords.NO_WINDOW,
    capsuleWords.PICTURE_FAILED,
  ];
}

function shorts(): string[] {
  const heard = read("renderer/app/shell/heard.ts");
  return [
    ...literals(heard, /acted\([^;]*?,\s*"([^"]+)"\)/g),
    ...literals(read("main/dictate/deliver.ts"), /copiedWords = [^`]*`([^`]+)`/g),
  ];
}

const CLEAN = (text: string) => {
  expect(text, text).not.toContain("—");
  expect(text.toLowerCase(), text).not.toMatch(/\bpill\b/);
  expect(text, text).not.toMatch(/⌥|\bOption\b|\bCtrl\b/);
};

describe("the capsule's word budget", () => {
  it("finds every kind of string it holds to the budget", () => {
    expect(pillLines().length).toBeGreaterThan(30);
    expect(sheetLines().length).toBeGreaterThan(5);
    expect(shorts().length).toBeGreaterThanOrEqual(3);
  });

  it("keeps every line in the bar to eight words", () => {
    for (const line of pillLines()) {
      expect(budgetWords(line), line).toBeLessThanOrEqual(8);
      CLEAN(line);
    }
    for (const act of Object.values(NOTICE_ACTS))
      expect(budgetWords(act.label)).toBeLessThanOrEqual(2);
  });

  it("keeps every done beat to four words", () => {
    for (const short of shorts()) {
      expect(budgetWords(short), short).toBeLessThanOrEqual(4);
      CLEAN(short);
    }
  });

  it("keeps every line in the sheet to twelve words", () => {
    for (const line of sheetLines()) {
      expect(budgetWords(line), line).toBeLessThanOrEqual(12);
      CLEAN(line);
    }
  });

  it("names two phrases that fit in seven words, on one row (P34)", () => {
    expect(capsuleWords.WHICH).toBe("Two phrases match. Say one in full.");
    expect(budgetWords(capsuleWords.WHICH)).toBe(7);
  });

  it("counts a template's slots as two words each", () => {
    expect(budgetWords("Reconnect ${app} first.")).toBe(4);
    expect(budgetWords("Still on your last ask.")).toBe(5);
  });
});
