// Every call in the renderer that sets a scroll, named with when it runs.
import { readdirSync, readFileSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { expect, it } from "vitest";

const ROOT = join(import.meta.dirname, "../../src/renderer");
const RULE_MODULE = "lib/scroll-into-view.ts";

function sources(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return sources(path);
    return /\.tsx?$/.test(entry.name) && !/\.(test|d)\.tsx?$/.test(entry.name) ? [path] : [];
  });
}

const code = (text: string) =>
  text
    .replace(/\/\*[\s\S]*?\*\//g, (c) => c.replace(/[^\n]/g, " "))
    .replace(/(^|[^:])\/\/.*$/gm, "$1");

const SETS_SCROLL =
  /scrollTop\s*[-+]?=(?!=)|scrollTo\??\.?\(|scrollBy\??\.?\(|scrollIntoView\??\.?\(|scrollToEnd\(|scrollToIndex\(|initialScroll\w*[:=]|bringIntoView\(|bringLitOnArrival\(|arrowIntoView\(|bringOpenedIntoView\(|revealRow\(/g;

function calls(): string[] {
  return sources(ROOT)
    .map((path) => ({
      name: relative(ROOT, path).split(sep).join("/"),
      text: readFileSync(path, "utf8"),
    }))
    .filter(({ name }) => name !== RULE_MODULE)
    .flatMap(({ name, text }) =>
      code(text)
        .split("\n")
        .map((line) => line.trim())
        .filter((line) => !line.startsWith("export function"))
        .flatMap((line) => [...line.matchAll(SETS_SCROLL)].map(() => `${name}: ${line}`)),
    )
    .sort();
}

const START = "the start as a page is first drawn: its top, or the scroll left (R1, R2, R5)";
const ARRIVAL = "as its page arrives, after the start: it stands (R3)";
const WITHIN = "inside a page already shown, on the user's press or a change it made";
const COME_BACK = "a come-back: the place left given back (Rule C.6, R5)";
const OTHER_PANE = "a pane that is not the page's (the rail, ⌘K's list)";
const RESIZE = "after a resize settles, an opened card brought back into view";

const NAMED: readonly (readonly [string, string, string])[] = [
  ["app/approvals/ApprovalsPage.tsx", 'found?.scrollIntoView?.({ block: "nearest" });', ARRIVAL],
  ["app/approvals/card-asking.tsx", "return bringOpenedIntoView(() =>", WITHIN],
  ["app/calendar/CalendarPage.tsx", 'rail.current?.scrollIntoView({ block: "start" });', WITHIN],
  [
    "app/cards/ProductCard.tsx",
    'child.scrollIntoView({ behavior: "smooth", inline: "start", block: "nearest" });',
    WITHIN,
  ],
  ["app/connectors/ConnectedList.tsx", "bringIntoView(card, { smooth: true });", WITHIN],
  [
    "app/files/PdfPages.tsx",
    'slot?.scrollIntoView?.({ behavior: "smooth", block: "start" });',
    WITHIN,
  ],
  [
    "app/files/SheetGrid.tsx",
    'cell?.scrollIntoView?.({ block: "nearest", inline: "nearest" });',
    WITHIN,
  ],
  ["app/first-launch/ChooseAi.tsx", "bringIntoView(box, { smooth: true });", WITHIN],
  [
    "app/documents/DocumentReader.tsx",
    'body.current?.querySelector(`[data-key="${key}"]`)?.scrollIntoView({',
    WITHIN,
  ],
  ["app/home/HomeOutput.tsx", "bringOpenedIntoView(() =>", WITHIN],
  [
    "app/make/MakePage.tsx",
    "if (main && main.scrollTop !== scrollAt.current) main.scrollTop = scrollAt.current;",
    WITHIN,
  ],
  [
    "app/meeting/MeetingPage.tsx",
    "document.getElementById(`meeting-${key}`)?.scrollIntoView({",
    ARRIVAL,
  ],
  ["app/needs/NeedsList.tsx", "bringOpenedIntoView(find);", WITHIN],
  ["app/needs/NeedsList.tsx", "if (Math.abs(off) >= 1) pane.scrollTop += off;", WITHIN],
  ["app/page-ask/PageAsk.tsx", 'newest.scrollIntoView({ block: "end" });', ARRIVAL],
  [
    "app/rolodex/RolodexPage.tsx",
    'target.scrollIntoView?.({ behavior: "smooth", block: "start" });',
    WITHIN,
  ],
  [
    "app/session/FullBox.tsx",
    "if (card) bringIntoView(card, { smooth: true, foot: cardFoot(card) });",
    WITHIN,
  ],
  ["app/session/LongChat.tsx", "initialScrollAtEnd={start === null}", ARRIVAL],
  [
    "app/session/LongChat.tsx",
    "{...(start !== null ? { initialScrollIndex: start } : {})}",
    ARRIVAL,
  ],
  ["app/session/LongChat.tsx", "void list.current?.scrollToEnd({ animated: false });", WITHIN],
  ["app/session/ReplyWords.tsx", "if (place.anchor) revealRow(place.anchor);", ARRIVAL],
  [
    "app/session/SessionMessages.tsx",
    "element.scrollTop += element.scrollHeight - before.height;",
    WITHIN,
  ],
  [
    "app/session/SessionMessages.tsx",
    "if (newQuestion || showsEnd(element)) element.scrollTop = element.scrollHeight;",
    ARRIVAL,
  ],
  [
    "app/session/SessionMessages.tsx",
    "void longList.current.scrollToEnd({ animated: !prefersReducedMotion() });",
    WITHIN,
  ],
  ["app/session/SessionPage.tsx", "target?.scrollIntoView({", WITHIN],
  ["app/settings/AutoReview.tsx", 'words.scrollIntoView?.({ block: "center" });', ARRIVAL],
  [
    "app/settings/SettingsPage.tsx",
    'else body.current?.closest("main")?.scrollTo?.({ top: 0 });',
    ARRIVAL,
  ],
  ["app/settings/SettingsPage.tsx", 'focused.scrollIntoView?.({ block: "center" });', ARRIVAL],
  [
    "app/shell/Palette.tsx",
    'document.getElementById(optionId(next))?.scrollIntoView({ block: "nearest" });',
    OTHER_PANE,
  ],
  ["app/shell/keep-place.ts", "else main.scrollTop = place.top;", COME_BACK],
  [
    "app/shell/keep-place.ts",
    "if (place.top === null || document.activeElement === row) bringIntoView(row);",
    COME_BACK,
  ],
  [
    "app/shell/keep-place.ts",
    'scroller.scrollTop += event.key === "ArrowDown" ? ARROW_STEP_PX : -ARROW_STEP_PX;',
    WITHIN,
  ],
  ["app/shell/Rail.tsx", 'here?.scrollIntoView?.({ block: "nearest" });', OTHER_PANE],
  ["app/shell/lit-in-view.ts", "bringLitOnArrival(frame);", ARRIVAL],
  [
    "app/shell/lit-in-view.ts",
    "if (card instanceof HTMLElement) bringIntoView(card, { smooth: true, foot: cardFoot(card) });",
    WITHIN,
  ],
  ["app/shell/open-in-view.ts", "bringIntoView(card, { foot: cardFoot(card) });", RESIZE],
  ["app/shell/reveal-row.ts", "row.scrollIntoView({", ARRIVAL],
  ["app/trail/TrailPage.tsx", "if (panel) bringIntoView(panel, { smooth: true });", WITHIN],
  [
    "app/trail/TrailPage.tsx",
    "if (receiptRef.current) bringIntoView(receiptRef.current, { smooth: true });",
    ARRIVAL,
  ],
  [
    "app/trail/TrailPage.tsx",
    'if (row) document.getElementById(row)?.scrollIntoView({ block: "center" });',
    ARRIVAL,
  ],
  ["app/views/ViewCard.tsx", "if (scroller) scroller.scrollTop += now - top.current;", WITHIN],
  ["app/work/Noticed.tsx", "bringOpenedIntoView(() =>", WITHIN],
  [
    "app/work/WorkPage.tsx",
    "if (frame && page && !wholeInView(frame)) bringIntoView(page, { smooth: true });",
    WITHIN,
  ],
  ["components/card-details.tsx", "bringOpenedIntoView(() =>", WITHIN],
  [
    "components/long-list.tsx",
    "{...(start !== null ? { initialScrollIndex: start } : {})}",
    ARRIVAL,
  ],
  ["components/long-list.tsx", "list.current?.scrollToIndex({", WITHIN],
  ["components/long-list.tsx", 'row?.scrollIntoView({ block: "nearest" });', WITHIN],
  [
    "components/ui/time-field.tsx",
    `rows.current?.querySelector('[data-lit=""]')?.scrollIntoView({ block: "center" }),`,
    WITHIN,
  ],
  ["components/use-roving-list.ts", "arrowIntoView(row, aheads);", WITHIN],
  ["components/voice-keys.tsx", "if (target) target.scrollTop = target.scrollHeight;", WITHIN],
  ["lib/starting-scroll.ts", "if (given?.isConnected) bringIntoView(given);", START],
  ["lib/starting-scroll.ts", "pane.scrollTop = top;", START],
  ["lib/starting-scroll.ts", "pane.scrollTop = top;", START],
  ["lib/use-message-jump.ts", "target.scrollIntoView({", WITHIN],
  ["lib/use-scroll-away.ts", "else pane.scrollTop = pane.scrollHeight;", WITHIN],
  ["lib/use-scroll-away.ts", "pane.scrollTo({", WITHIN],
];

it("every call that sets a scroll is named, with when it runs", () => {
  expect(calls()).toEqual(NAMED.map(([file, line]) => `${file}: ${line}`).sort());
});

it("the calls a page makes as it arrives are the ones that stand, unchanged", () => {
  expect(
    NAMED.filter(([, , kind]) => kind === ARRIVAL)
      .map(([file]) => file)
      .filter((file, at, all) => all.indexOf(file) === at),
  ).toEqual([
    "app/approvals/ApprovalsPage.tsx",
    "app/meeting/MeetingPage.tsx",
    "app/page-ask/PageAsk.tsx",
    "app/session/LongChat.tsx",
    "app/session/ReplyWords.tsx",
    "app/session/SessionMessages.tsx",
    "app/settings/AutoReview.tsx",
    "app/settings/SettingsPage.tsx",
    "app/shell/lit-in-view.ts",
    "app/shell/reveal-row.ts",
    "app/trail/TrailPage.tsx",
    "components/long-list.tsx",
  ]);
});
