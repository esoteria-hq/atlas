// Every place the renderer moves focus, counted per call: a call that runs after a wait (a read
// landing, a frame, a timer) goes through the one rule, `focusFree` in `app/shell/keep-place.ts`,
// and every other call is named here with why it needs none. A new `.focus(` or `autoFocus`
// anywhere in the renderer fails this test until it is either behind the rule or named and counted
// below; nothing is excused by its file.
import { readdirSync, readFileSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { expect, it } from "vitest";

const ROOT = join(import.meta.dirname, "../../src/renderer");

function sources(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return sources(path);
    return /\.tsx?$/.test(entry.name) && !/\.(test|d)\.tsx?$/.test(entry.name) ? [path] : [];
  });
}

/** The file's code with its comments blanked, line for line. */
const code = (text: string) =>
  text
    .replace(/\/\*[\s\S]*?\*\//g, (c) => c.replace(/[^\n]/g, " "))
    .replace(/(^|[^:])\/\/.*$/gm, "$1");

const FILES = sources(ROOT).map((path) => ({
  name: relative(ROOT, path).split(sep).join("/"),
  lines: code(readFileSync(path, "utf8")).split("\n"),
}));

function calls(pattern: RegExp): string[] {
  return FILES.flatMap(({ name, lines }) =>
    lines.flatMap((line) =>
      [...line.matchAll(new RegExp(pattern, "g"))].map(() => `${name}: ${line.trim()}`),
    ),
  ).sort();
}

const RULE = "after a wait, by the rule";
const SHOWN = "the shown focus (showFocus); each caller is named in SHOWN_CALLS";
const PRESS = "in the user's own key or click handler, or a layer's close, with no wait between";
const FRAME = "one or two frames after the user's own press (A-HELD-3 (5): accepted)";
const STATE = "on a state change the user's own press made, or on mount";
const FOCUS_PICTURE =
  'document.querySelector<HTMLElement>("[data-pointed-picture]")?.focus({ preventScroll: true });';
const TAKEOVER = "the too-old notice takes over the window as it mounts, on purpose";
const FOLD_KEY = "the fold key's own focus, kept as the key moves on a fold (10.21 G6)";
const LONG_LIST =
  "Home or End in a long list: after its scroll lands, then a frame (measured, accepted)";

/**
 * Every call of `showFocus`: one after a wait checks the rule; one a frame after the user's own key
 * is `FRAME`.
 */
const SHOWN_CALLS: readonly (readonly [string, string, typeof RULE | typeof FRAME])[] = [
  ["app/calendar/MonthGrid.tsx", "if (day instanceof HTMLElement) showFocus(day);", FRAME],
  ["app/shell/keep-place.ts", "if (shown) showFocus(row);", RULE],
  ["components/ui/date-field.tsx", "if (day instanceof HTMLElement) showFocus(day);", FRAME],
];

const FOCUS_CALLS: readonly (readonly [string, string, string])[] = [
  [
    "app/approvals/ApprovalCardView.tsx",
    'fields.current?.querySelector<HTMLElement>(`[aria-label="${focusOn.current}"]`)?.focus();',
    STATE,
  ],
  ["app/approvals/ApprovalsPage.tsx", "sheet.focus({ preventScroll: true });", RULE],
  ["app/approvals/in-place.tsx", "if (focused) box.current?.focus();", STATE],
  ["app/cards/DismissReasons.tsx", 'node.querySelector<HTMLElement>("button")?.focus();', RULE],
  ["app/calendar/CalendarPage.tsx", "createKey.current?.focus();", PRESS],
  ["app/calendar/CalendarPage.tsx", "rail.current?.focus({ preventScroll: true });", FRAME],
  ["app/connectors/ConnectedList.tsx", "card.focus({ preventScroll: true });", PRESS],
  ["app/files/ReviewCommentsTray.tsx", "cancel.current?.focus();", PRESS],
  ["app/files/SheetGrid.tsx", "gridRef.current?.focus({ preventScroll: true });", PRESS],
  [
    "app/home/AskBox.tsx",
    "{takesFiles && <FileDrop onFiles={files.add} onDropped={() => field.current?.focus()} />}",
    PRESS,
  ],
  ["app/home/home-parts.tsx", "row.current?.focus();", PRESS],
  [
    "app/first-launch/ChooseAi.tsx",
    'box.querySelector<HTMLElement>("select, input")?.focus({ preventScroll: true });',
    STATE,
  ],
  [
    "app/make/MakeBox.tsx",
    'if (fieldRef && typeof fieldRef === "object") fieldRef.current?.focus();',
    PRESS,
  ],
  ["app/make/MakeBox.tsx", "row.focus();", PRESS],
  ["app/make/MakePage.tsx", "field.current?.focus({ preventScroll: true });", STATE],
  ["app/make/MakePage.tsx", "box.focus();", FRAME],
  ["app/make/MakePage.tsx", "field.current?.focus();", PRESS],
  ["app/make/MakePage.tsx", "if (target) nextFrame(() => field.current?.focus());", FRAME],
  ["app/make/MakePage.tsx", "tile?.focus({ preventScroll: true });", FRAME],
  ["app/make/MakePage.tsx", "?.focus({ preventScroll: true }),", FRAME],
  ["app/make/PointedPicture.tsx", FOCUS_PICTURE, FRAME],
  [
    "app/make/PointedPicture.tsx",
    'if (stage && focusFree(stage.closest("main"))) stage.focus({ preventScroll: true });',
    RULE,
  ],
  [
    "app/make/PointedPicture.tsx",
    "nextFrame(() => (opener.current ? opener.current.focus() : focusPicture()));",
    FRAME,
  ],
  [
    "app/make/PointedPicture.tsx",
    'nextFrame(() => list.current?.querySelectorAll("button")[MOST_NAMED_KEYS]?.focus());',
    FRAME,
  ],
  [
    "app/meeting/MeetingPage.tsx",
    'if (verdict === "down") nextFrame(() => field.current?.focus());',
    FRAME,
  ],
  ["app/memory/FileSections.tsx", "cancel.current?.focus();", PRESS],
  ["app/memory/LineSections.tsx", "if (first instanceof HTMLElement) first.focus();", STATE],
  ["app/needs/NeedsList.tsx", "here.focus({ preventScroll: true });", RULE],
  [
    "app/onboarding/Onboarding.tsx",
    "if (title instanceof HTMLElement) title.focus({ preventScroll: true });",
    STATE,
  ],
  ["app/page-ask/PageAnswers.tsx", "field.current?.focus();", PRESS],
  [
    "app/person/PageFacts.tsx",
    "(rovingRows(list).find((row) => !before.includes(row)) ?? after)?.focus();",
    PRESS,
  ],
  ["app/person/PersonPage.tsx", "const fix = () => askField.current?.focus();", PRESS],
  ["app/rolodex/RolodexPage.tsx", "target.focus({ preventScroll: true });", PRESS],
  ["app/routines/SuggestedRows.tsx", "else addKey.current?.focus();", PRESS],
  ["app/screen/page-view.ts", "field.focus({ preventScroll: true });", PRESS],
  ["app/screen/page-view.ts", "field.focus({ preventScroll: true });", PRESS],
  ["app/screen/page-view.ts", "if (!viewOnly) field.focus({ preventScroll: true });", PRESS],
  ["app/session/CodeBrowserTab.tsx", 'if (box?.put(text, "Browser preview")) box.focus();', PRESS],
  ["app/session/CodePrPanel.tsx", "box.focus();", PRESS],
  [
    "app/session/CodeDiffViewer.tsx",
    'else if (box?.put(text, path ? `Note on ${path}` : "Review note")) box.focus();',
    PRESS,
  ],
  [
    "app/session/CodePtyTerminal.tsx",
    'if (focusFree(host.closest("main"))) terminal.focus();',
    RULE,
  ],
  ["app/session/CodePtyTerminal.tsx", "term?.focus();", PRESS],
  ["app/session/Composer.tsx", "focus: () => field.current?.focus(),", PRESS],
  ["app/session/Composer.tsx", "target.focus();", FRAME],
  ["app/session/Composer.tsx", "field.current?.focus();", PRESS],
  ["app/session/Composer.tsx", "box.focus({ preventScroll: true });", RULE],
  ["app/session/Composer.tsx", "field.current?.focus();", PRESS],
  [
    "app/session/Composer.tsx",
    "{takesFiles && <FileDrop onFiles={files.add} onDropped={() => field.current?.focus()} />}",
    PRESS,
  ],
  ["app/session/MessageEditor.tsx", "element?.focus();", STATE],
  [
    "app/session/RailSessions.tsx",
    "if (document.activeElement !== field) field.focus({ preventScroll: true });",
    RULE,
  ],
  ["app/session/SessionPage.tsx", "boxHandles.focus();", PRESS],
  [
    "app/session/SessionPage.tsx",
    'nextFrame(() => document.querySelector<HTMLElement>("aside[data-pane]")?.focus());',
    FRAME,
  ],
  ["app/session/box-handle.ts", "focus: () => current?.focus(),", PRESS],
  ["app/settings/AutoReview.tsx", 'if (focusFree(words.closest("main"))) words.focus();', RULE],
  ["app/settings/SettingsPage.tsx", "?.focus({ preventScroll: true });", PRESS],
  ["app/settings/SettingsPage.tsx", "nextFrame(() => firstControl(body.current)?.focus());", FRAME],
  ["app/settings/SettingsPage.tsx", "section.focus();", PRESS],
  ["app/shell/Rail.tsx", "key.focus({ preventScroll: true });", FOLD_KEY],
  ["app/shell/RailMenus.tsx", "this.key?.focus({ preventScroll: true });", PRESS],
  ["app/shell/Shell.tsx", "if (main) main.focus({ preventScroll: true });", PRESS],
  [
    "app/shell/ShortcutsModal.tsx",
    "if (opener instanceof HTMLElement && opener.isConnected) opener.focus();",
    PRESS,
  ],
  ["app/shell/Updates.tsx", "box.current?.focus();", TAKEOVER],
  ["app/shell/keep-place.ts", 'if (focusFree(target.closest("main"), note)) target.focus();', RULE],
  [
    "app/shell/keep-place.ts",
    'if (focusFree(target.closest("main"))) target.focus({ preventScroll: true });',
    RULE,
  ],
  ["app/shell/keep-place.ts", "else if (keyboardLed()) row.focus({ preventScroll: true });", RULE],
  ["app/shell/keep-place.ts", "(list ?? main).focus({ preventScroll: true });", RULE],
  [
    "app/shell/keep-place.ts",
    "if (free() && !overlaid()) (readingScroller(main) ?? main).focus({ preventScroll: true });",
    RULE,
  ],
  ["app/shell/keep-place.ts", "target.focus();", PRESS],
  ["app/shell/keep-place.ts", "scroller.focus({ preventScroll: true });", PRESS],
  ["app/trail/TrailPage.tsx", "if (row) document.getElementById(rowId(row))?.focus();", PRESS],
  ["app/trail/TrailPage.tsx", "event.currentTarget.focus({ preventScroll: true });", PRESS],
  ["app/trail/trail-rows.tsx", "button.current?.focus();", PRESS],
  [
    "app/views/ViewCard.tsx",
    'surface.current?.querySelector<HTMLIFrameElement>("iframe[data-view]")?.focus();',
    PRESS,
  ],
  ["app/views/ViewFoot.tsx", "box?.focus();", PRESS],
  [
    "app/views/ViewPane.tsx",
    'event.currentTarget.querySelector<HTMLIFrameElement>("iframe[data-view]")?.focus();',
    PRESS,
  ],
  [
    "app/views/use-chat-views.ts",
    'frame.closest<HTMLElement>("[data-view-card], [data-view-body]")?.focus();',
    PRESS,
  ],
  ["app/work/AreaBox.tsx", "row.focus();", PRESS],
  ["app/work/Noticed.tsx", "?.focus({ preventScroll: true }),", FRAME],
  ["app/work/Noticed.tsx", "place.current?.focus({ preventScroll: true });", STATE],
  [
    "app/work/WorkOverview.tsx",
    "<FileDrop onFiles={files.add} onDropped={() => field.current?.focus()} />",
    PRESS,
  ],
  ["app/work/WorkPage.tsx", "?.focus({ preventScroll: true }),", FRAME],
  ["app/work/WorkPage.tsx", "el.focus({ preventScroll: true });", FRAME],
  ["app/work/WorkPage.tsx", "if (focusFree(main)) into.focus({ preventScroll: true });", RULE],
  ["app/work/start.ts", "box.focus({ preventScroll: true });", RULE],
  ["components/card-details.tsx", "back.current?.focus();", PRESS],
  ["components/modal.tsx", "if (lost) openers.find((at) => at.isConnected)?.focus();", PRESS],
  ["components/modal.tsx", "target.focus();", PRESS],
  [
    "components/fold-row.tsx",
    "if (before) nextFrame(() => nextFrame(() => revealed(scope, before)?.focus()));",
    FRAME,
  ],
  ["components/long-list.tsx", "row?.focus();", LONG_LIST],
  ["components/open-layer.tsx", "back.current?.focus();", PRESS],
  ["components/page.tsx", "if (picked instanceof HTMLElement) picked.focus();", FRAME],
  ["components/ui/date-field.tsx", "chosen.focus();", PRESS],
  ["components/ui/dialog.tsx", "cancel.focus();", PRESS],
  ["components/ui/search-field.tsx", "row.focus();", PRESS],
  ["components/use-roving-list.ts", "to.focus();", PRESS],
  ["components/use-roving-list.ts", "row.focus({ preventScroll: true });", PRESS],
  ["components/use-roving-list.ts", "field.focus();", PRESS],
  ["components/use-roving-list.ts", "field.focus();", PRESS],
  ["components/use-toolbar.ts", "next.focus();", PRESS],
  [
    "lib/keyboard-focus.ts",
    "target.focus({ preventScroll: true, ...{ focusVisible: true } });",
    SHOWN,
  ],
];

/**
 * The `autoFocus` props: each mounts on the user's own press, so none can take focus after a read.
 */
const AUTO_FOCUS: readonly (readonly [string, string])[] = [
  ["app/approvals/card-revision.tsx", "What should change?, on Change it in words"],
  [
    "app/capsule/ComposeViews.tsx",
    "Ask Atlas about this selection, when Point-and-Chat opens after picking a screen region",
  ],
  ["app/calendar/MeetingGuests.tsx", "Find someone, as the invited drawer opens"],
  ["app/files/ReviewCommentsTray.tsx", "Comment note, when the user clicks to add a comment"],
  ["app/rolodex/AddPageSheet.tsx", "Name field, as Add person or company opens"],
  ["app/screen/BrowserBar.tsx", "Find in page field, on the user's Find press"],
  ["app/screen/ScreenPane.tsx", "Page prompt input, when a JS prompt modal opens"],
  ["app/meeting/MeetingIdentity.tsx", "Meeting name, on the user's press"],
  ["app/meeting/TranscriptTab.tsx", "a speaker's name, on the user's press"],
  ["app/memory/FileSections.tsx", "the fix field, on the user's Fix"],
  ["app/memory/FileSections.tsx", "the selling answer's edit, on the user's Edit"],
  ["app/session/RenameField.tsx", "Rename, on the user's Rename"],
  ["app/settings/BringingTab.tsx", "what Atlas noticed, on the user's Correct"],
  ["app/shell/Palette.tsx", "Search, as the palette opens on ⌘K"],
  [
    "app/where-atlas-runs/ConnectByCode.tsx",
    "Paste the connect code, as Welcome's Connect to it opens on the user's press",
  ],
];

const listed = FOCUS_CALLS.map(([file, call]) => `${file}: ${call}`).sort();

it("every .focus( in the renderer is behind the one rule or named and counted here", () => {
  const found = calls(/\.focus\(/);
  expect(found).toEqual(listed);
  expect(found.filter((call) => !call.startsWith("app/shell/keep-place.ts:"))).toHaveLength(93);
  expect(found.filter((call) => call.startsWith("app/shell/keep-place.ts:"))).toHaveLength(7);
});

/** Whether every line of `file` whose code is `call` has the rule checked on it or in the twelve
 * lines above it; false when no line is. */
function checkedAt(file: string, call: (line: string) => boolean): boolean {
  const lines = FILES.find((each) => each.name === file)?.lines ?? [];
  const at = lines.flatMap((line, index) => (call(line.trim()) ? [index] : []));
  return (
    at.length > 0 &&
    at.every((index) =>
      lines
        .slice(Math.max(0, index - 12), index + 1)
        .some((line) => /focusFree\(|\bfree\(\)/.test(line) && !/\bconst free = /.test(line)),
    )
  );
}

it("every call listed as after a wait checks the rule at that call", () => {
  const unchecked = FOCUS_CALLS.filter(([, , why]) => why === RULE).flatMap(([file, call]) =>
    checkedAt(file, (line) => line === call) ? [] : [`${file}: ${call}`],
  );
  expect(unchecked).toEqual([]);
});

const isShown = (line: string) => /\bshowFocus\(/.test(line) && !/function showFocus\(/.test(line);
const OTHER_WAIT =
  /\bawait\b|\bafter\(|\bsetTimeout\(|\bwhenIdle\(|\.then\(|\buse(Layout)?Effect\(|\brequestAnimationFrame\(/;

/**
 * Whether every line of `file` whose code is `call` sits one `nextFrame(` after a key handler
 * opens,
 * with no other wait between; false when no line is. */
function oneFrameAfterKey(file: string, call: string): boolean {
  const lines = FILES.find((each) => each.name === file)?.lines ?? [];
  const at = lines.flatMap((line, index) => (line.trim() === call ? [index] : []));
  return (
    at.length > 0 &&
    at.every((index) => {
      const above = lines.slice(Math.max(0, index - 12), index + 1);
      const key = above.map((line) => /\(event: KeyboardEvent\b/.test(line)).lastIndexOf(true);
      if (key < 0) return false;
      const since = above.slice(key);
      const frames = since.join("\n").match(/\bnextFrame\(/g) ?? [];
      return (
        frames.length === 1 &&
        /\bnextFrame\(/.test(above.slice(-4).join("\n")) &&
        !since.some((line) => OTHER_WAIT.test(line))
      );
    })
  );
}

it("every call of showFocus is named here, and checks the rule or runs one frame after the user's own key", () => {
  const shown = FOCUS_CALLS.filter(([, , why]) => why === SHOWN);
  expect(shown.map(([file]) => file)).toEqual(["lib/keyboard-focus.ts"]);
  const found = FILES.flatMap(({ name, lines }) =>
    lines.flatMap((line) => (isShown(line) ? [`${name}: ${line.trim()}`] : [])),
  ).sort();
  expect(found).toEqual(SHOWN_CALLS.map(([file, call]) => `${file}: ${call}`).sort());
  expect(found).toHaveLength(3);
  const unchecked = SHOWN_CALLS.filter(([, , why]) => why === RULE).flatMap(([file, call]) =>
    checkedAt(file, (line) => line === call) ? [] : [`${file}: ${call}`],
  );
  expect(unchecked).toEqual([]);
  const late = SHOWN_CALLS.filter(([, , why]) => why === FRAME).flatMap(([file, call]) =>
    oneFrameAfterKey(file, call) ? [] : [`${file}: ${call}`],
  );
  expect(late).toEqual([]);
});

it("every autoFocus prop in the renderer is named and counted here", () => {
  const found = FILES.flatMap(({ name, lines }) =>
    lines.flatMap((line) => (/\bautoFocus\b/.test(line) ? [name] : [])),
  ).sort();
  expect(found).toEqual(AUTO_FOCUS.map(([file]) => file).sort());
  expect(found).toHaveLength(15);
});
