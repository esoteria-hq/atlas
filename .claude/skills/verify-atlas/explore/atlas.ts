// The rules Bombadil checks at every step of `explore`, and how it moves through Atlas's main window.
// A rule here is a promise AGENTS.md makes about what the user sees; every exported formula is
// checked and every exported generator is used (https://antithesishq.github.io/bombadil/).
import { always, eventually, now } from "@antithesishq/bombadil";
import { isAction, type Range } from "@antithesishq/bombadil/actions";
import { actions, extract, weighted, type Point } from "@antithesishq/bombadil/browser";
import {
  clicks,
  inputs,
  navigation,
  scroll,
  waitOnce,
} from "@antithesishq/bombadil/browser/defaults/actions";
// Written beside this file by `explore`: the engine's registered tool names.
import toolNames from "./tool-names.json" with { type: "json" };

export {
  noConsoleErrors,
  noHttpErrorCodes,
  noUncaughtExceptions,
  noUnhandledPromiseRejections,
} from "@antithesishq/bombadil/browser/defaults/properties";

// A card without a figure has no chip. A financial chip pairs a number with Grow or Save.
const badTags = extract((state) => {
  const tops = state.document.querySelectorAll("[data-need] [data-card-top]");
  return Array.from(tops).flatMap((top) => {
    if (top.querySelector("[data-card-state]")) return [];
    const labels = Array.from(top.querySelectorAll("span")).filter((span) =>
      !span.childElementCount && /^(Grow|Save|Answer)$/.test(span.textContent?.trim() ?? ""),
    );
    return labels.flatMap((label) => {
      const chip = label.parentElement?.textContent ?? "";
      return label.textContent?.trim() === "Answer" || !/\d/.test(chip) ? [chip] : [];
    });
  });
});

export const moneyLabelsHaveFigures = always(() => badTags.current.length === 0);

/** The words on screen, excluding user-entered text, recorded task steps, and verbatim skill or
 * template instruction viewers. */
function shownWords(document: Document): string {
  const skip = [
    "input",
    "textarea",
    "[contenteditable]",
    '[aria-label="Recorded task steps"]',
    '[aria-label="Skill file view"]',
    '[aria-label="Template memories"]',
    '[aria-label="Template skills"] pre',
    '[aria-label="Template routines"] pre',
  ].join(", ");
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const words: string[] = [];
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    if (!node.parentElement?.closest(skip)) words.push(node.textContent ?? "");
  }
  return words.join(" ");
}

// Two or more joined words ("SendToUser"): one-word names ("Read", "Shell") are ordinary words.
const TOOL_NAME = new RegExp(
  `\\b(${(toolNames as string[]).filter((name) => /^(?:[A-Z][a-z0-9]+){2,}$/.test(name)).join("|")})\\b`,
);
const RAW_VALUE = /\b(undefined|NaN)\b|\[object Object\]|Invalid Date/;

const leaks = extract((state) => {
  const words = shownWords(state.document);
  return {
    toolName: TOOL_NAME.exec(words)?.[0] ?? null,
    rawValue: RAW_VALUE.exec(words)?.[0] ?? null,
  };
});

/** Atlas's work shows as its messages, cards and Status line, in the engine's words for each step,
 * never a tool's name (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md). */
export const noToolNamesShown = always(() => leaks.current.toolName === null);

/** No value the code failed to fill in reaches the screen. */
export const noRawValuesShown = always(() => leaks.current.rawValue === null);

const working = extract((state) =>
  Array.from(state.document.querySelectorAll("[data-card]"))
    .filter((card) => card.querySelector('[data-card-state="working"]'))
    .map((card) => card.getAttribute("data-card") ?? ""),
);

/** A card the user pressed (Send, Allow, Book) is working, and settles within a minute. */
export const workingCardsSettle = always(() => {
  const pressed = working.current;
  return now(() => pressed.length === 0).or(
    eventually(() => pressed.every((id) => !working.current.includes(id))).within(60, "seconds"),
  );
});

// Clicks that would end the run rather than test Atlas.
const ENDS_THE_RUN = /\b(sign out|log out|quit|restart|reset|uninstall)\b/i;

const offLimits = extract((state) =>
  Array.from(state.document.querySelectorAll("button, a, [role=button], [role=menuitem]"))
    .filter((element) =>
      ENDS_THE_RUN.test(`${element.getAttribute("aria-label") ?? ""} ${element.textContent ?? ""}`),
    )
    .map((element) => {
      const { left, top, right, bottom } = element.getBoundingClientRect();
      return { left, top, right, bottom };
    }),
);

function offLimitsAt({ x, y }: Point<Range>): boolean {
  if (typeof x !== "number" || typeof y !== "number") return false;
  return offLimits.current.some(
    (box) => x >= box.left && x <= box.right && y >= box.top && y <= box.bottom,
  );
}

const area = extract(({ document }) => {
  if (document.querySelector('main [role="log"][aria-label="Messages"]')) return "Chat";
  const sections = [
    "Home",
    "Needs you",
    "Routines",
    "Connectors",
    "Plugins",
    "Activity",
    "Library",
    "Settings",
    "Work",
    "Calendar",
    "People",
  ];
  return sections.find((name) => document.title.endsWith(name + " · Atlas")) ?? "Other";
});

const allowedClicks = clicks.filter((action) =>
  !(isAction(action, "Click") && offLimitsAt(action.Click.point)),
);

// Give decisions and their entry points extra weight even on screens with many unrelated buttons.
const decisions = allowedClicks.filter((action) => {
  if (!isAction(action, "Click")) return false;
  const { accessibleName, textContent } = action.Click.fingerprint;
  const label = accessibleName ?? textContent ?? "";
  return label !== area.current &&
    /^(Needs you|Routines|\d+ routines? on|Plugins|Start a new chat|Connectors|Send|Discard|Edit|Disconnect|Pause|Resume|Undo)\b|account and settings|needs your yes/i.test(label);
});

export const moves = weighted([
  [100, allowedClicks],
  [25, decisions],
  [60, inputs],
  [20, scroll],
  [5, waitOnce],
  [1, navigation],
  // A page just reloaded can have nothing to press yet: waiting is always a move.
  [2, actions(() => ["Wait"])],
]);
