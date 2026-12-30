// Every place the renderer moves focus, counted per call: a call that runs after a wait (a read
// landing, a frame, a timer) goes through the one rule, `focusFree` in `app/shell/keep-place.ts`,
// and every other call is named here with why it needs none. A new `.focus(` or `autoFocus`
// anywhere in the renderer fails this test until it is either behind the rule or named and counted
// below; nothing is excused by its file.
//
// Where the count stands: 61 `.focus(` calls outside keep-place at f97da5c4f. This branch takes
// three away (Signed out's two and the Plan's screen's one, now `focusOnShow`) and adds one
// (Auto-review's Edit rule, which was an `autoFocus`): 59 outside keep-place, and keep-place's 6.
// Note five (10.8) moves Next's own shown focus into `showFocus` (lib/keyboard-focus.ts, one out
// and one in) and gives keep-place a seventh: focus on the list, or main, in a come-back with no
// key. Recounted at the join with the area pages: Next is gone (its one, a frame after a card
// closes, is Noticed's now) and the area pages add seven (the box's ArrowDown, Noticed's two,
// WorkPage's four, its day-one box by the rule): 65 outside keep-place, keep-place's 7. Make's site
// view adds one at the landing: its tile takes focus back a frame after the Escape that closed the
// view: 66. The day key moves the month's focus, one frame after its key, into `showFocus`, one out
// and none in (`showFocus`'s own `.focus(` is already counted): 65 outside keep-place, keep-place's
// 7; and `showFocus` now has four callers, each named in `SHOWN_CALLS`. The rail's fold key adds
// its own row, kept as the key moves on a fold: 66. The 14 `autoFocus` props are 10: the question
// card's own words, the write-up's Tell Atlas box and Auto-review's rule take focus by the rule
// now, and AnswerBox no longer passes one on. Home's ask box takes files, its field taking focus on
// a drop as the chat's box does: 67 outside keep-place. The rail's Work and account menus put focus
// on their key as they close on a choice, before its page opens, as a rail row's click leaves it:
// 68. The reasons a dismissed card of Atlas's own work asks for take focus by the rule, the Dismiss
// key gone with its card: one more. Correct on a line Atlas noticed (Settings' What Atlas brings
// you) opens its box focused: 11 `autoFocus` props. A Rolodex page's Show N more hands focus to the
// first row it showed: 71 outside keep-place. Add a key on a first launch's Which AI puts focus in
// the key form it opened, as the form is drawn: 72. Closing Find a time or the New meeting form
// puts focus back on the New meeting key, on the layer's own close:
// 73. The Work menu gives way to the Work row and its areas: its key's focus on a choice goes, and
// the Right arrow on the row and the Left arrow on an area move focus between them in their own key
// handlers, the areas shown first with no wait: 74 then 75 (the account menu's key keeps the shared
// `MenuChoice` line). The area page's `All N` under the box goes with its line of starts, and its
// two presses into the gallery with it: 73. An opened file's Ask about this puts focus in Make's
// box on its press: 75. An area's Tune, beside its title, takes focus back as its card closes, on
// the layer's own close: 76. Atlas's Chrome's page on the Screen puts focus in its own field on the
// user's press, so their keys reach the page: 77. A picture opened in Make takes six more: its
// note's first Escape goes to Cancel, a chosen kind or shape puts the caret back in the box, a
// comment left goes back to the part's key or the picture (two), More goes to the first name it
// showed, and a new version takes the focus the old one held, by the rule. The pages that go
// sideways add arrows between a lane and its box or strip (Make's two, Routines' four), a
// question's answers (four), the look a shelf's piece opens to (two) and the orb's own two; the
// Rolodex's one goes. With what the pages before them added to the list below: 119. A letter typed
// from rest is no longer handed to Needs you's open question, and its two go: 117.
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
const ORB_MOVED = "the orb's own focus, given back as its element goes from one box to the next";
const ORB_OWED =
  "a tick after Search or ask, opened from the orb's menu, is put away; only where nothing has focus";
const CARD_GOES =
  "as the answered card goes, only where it had focus or nothing did (useQuestionKeys, `leave`)";
const TAKEOVER = "the too-old notice takes over the window as it mounts, on purpose";
const FOLD_KEY = "the fold key's own focus, kept as the key moves on a fold (10.21 G6)";
const LONG_LIST =
  "Home or End in a long list: after its scroll lands, then a frame (measured, accepted)";

/**
 * Every call of `showFocus`: one after a wait checks the rule; one a frame after the user's own key
 * is `FRAME`.
 */
const SHOWN_CALLS: readonly (readonly [string, string, typeof RULE | typeof FRAME])[] = [
  ["app/calendar/DayStrip.tsx", "if (day instanceof HTMLElement) showFocus(day);", FRAME],
  ["app/calendar/use-day-walk.ts", "else showFocus(key);", RULE],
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
  [
    "app/approvals/edit-line.tsx",
    '(faces?.[at] ?? line.current?.querySelector<HTMLElement>("input"))?.focus();',
    PRESS,
  ],
  ["app/approvals/in-place.tsx", "if (focused) box.current?.focus();", STATE],
  ["app/cards/AnswerTray.tsx", "to.focus();", PRESS],
  ["app/cards/use-asking.ts", "const write = () => ownWords.current?.focus();", PRESS],
  [
    "app/cards/use-asking.ts",
    'if (cell(":focus")) cell(`[data-answer="${only?.options.indexOf(option)}"]`)?.focus();',
    PRESS,
  ],
  ["app/cards/use-asking.ts", "if (onItsKeys) picked?.focus();", PRESS],
  // One line, two calls.
  [
    "app/cards/use-asking.ts",
    'boxes ? boxes.focus() : document.querySelector("main")?.focus({ preventScroll: true }),',
    CARD_GOES,
  ],
  [
    "app/cards/use-asking.ts",
    'boxes ? boxes.focus() : document.querySelector("main")?.focus({ preventScroll: true }),',
    CARD_GOES,
  ],
  ["app/cards/DismissReasons.tsx", 'node.querySelector<HTMLElement>("button")?.focus();', RULE],
  ["app/calendar/CalendarPage.tsx", "createKey.current?.focus();", PRESS],
  [
    "app/calendar/use-day-walk.ts",
    "if (document.documentElement.dataset.keyboard === undefined) key.focus({ preventScroll: true });",
    RULE,
  ],
  [
    "app/calendar/MeetingLeaf.tsx",
    'leaf.current.querySelector<HTMLElement>(".leaf-head")?.focus();',
    PRESS,
  ],
  [
    "app/connectors/Lane.tsx",
    "beside(event.currentTarget, row, way)?.focus({ preventScroll: true });",
    PRESS,
  ],
  [
    "app/connectors/Lane.tsx",
    'laneNow()?.querySelector<HTMLElement>("[data-roving]")?.focus({ preventScroll: true });',
    PRESS,
  ],
  ["app/plugins/TeammatesTab.tsx", "?.focus({ preventScroll: true });", PRESS],
  ["components/modal.tsx", "if (content) content.focus();", PRESS],
  ["app/plugins/SkillsTab.tsx", "event.currentTarget.focus({ preventScroll: true });", PRESS],
  ["app/files/ReviewCommentsTray.tsx", "cancel.current?.focus();", PRESS],
  ["app/files/SheetGrid.tsx", "gridRef.current?.focus({ preventScroll: true });", PRESS],
  ["app/home/AskBox.tsx", "field.current?.focus();", PRESS],
  [
    "app/home/home-parts.tsx",
    "if (!inAskBox()) row.current?.focus({ preventScroll: true });",
    PRESS,
  ],
  ["app/home/home-row.tsx", "stop.focus({ preventScroll: true });", PRESS],
  ["components/row-hand.ts", "first.focus({ preventScroll: true });", PRESS],
  ["components/row-hand.ts", "card?.focus({ preventScroll: true });", STATE],
  ["components/toast.tsx", "?.focus({ preventScroll: true });", FRAME],
  ["lib/go-to.ts", "to?.focus({ preventScroll: true });", PRESS],
  ["components/row-hand.ts", "pressed.focus({ preventScroll: true });", PRESS],
  ["components/row-hand.ts", "stop?.focus({ preventScroll: true });", PRESS],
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
  ["app/library/LibraryPage.tsx", "?.focus(),", FRAME],
  ["app/make/MakeBox.tsx", "stop.focus();", PRESS],
  [
    "app/make/MakePage.tsx",
    'if (event.key === "ArrowDown" && document.activeElement === was) field.current?.focus();',
    PRESS,
  ],
  // The look takes focus as it opens; its piece has it back a frame after the look lets go.
  [
    "app/make/shelf/QuickLook.tsx",
    "if (event.currentTarget instanceof HTMLElement) event.currentTarget.focus();",
    STATE,
  ],
  [
    "app/make/shelf/use-look.ts",
    'piece?.querySelector<HTMLElement>("[data-roving]")?.focus({ preventScroll: true });',
    FRAME,
  ],
  ["app/make/MakePage.tsx", "box.focus();", FRAME],
  ["app/make/MakePage.tsx", "field.current?.focus();", PRESS],
  ["app/make/MakePage.tsx", "nextFrame(() => field.current?.focus());", FRAME],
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
    'if (back instanceof HTMLElement && focusFree(back.closest("main"), press)) back.focus();',
    RULE,
  ],
  ["app/meeting/MeetingPage.tsx", "part.focus({ preventScroll: true });", RULE],
  ["app/memory/FileSections.tsx", "cancel.current?.focus();", PRESS],
  ["app/memory/LineSections.tsx", "if (first instanceof HTMLElement) first.focus();", STATE],
  ["app/memory/MemoryOverview.tsx", "field.current?.focus();", PRESS],
  ["app/needs/NeedsList.tsx", "here.focus({ preventScroll: true });", RULE],
  [
    "app/needs/tray-motion.ts",
    'near?.querySelector<HTMLElement>("button")?.focus({ preventScroll: true });',
    PRESS,
  ],
  ["app/needs/tray-motion.ts", "card.focus({ preventScroll: true });", PRESS],
  ["app/needs/tray-motion.ts", "stop.focus({ preventScroll: true });", PRESS],
  [
    "app/onboarding/Onboarding.tsx",
    "if (title instanceof HTMLElement) title.focus({ preventScroll: true });",
    STATE,
  ],
  [
    "app/page-ask/PageAsk.tsx",
    "if (!conversation) (given ?? ownField).current?.focus({ preventScroll: true });",
    PRESS,
  ],
  ["app/page-ask/PageAnswers.tsx", "if (busy) field.current?.focus();", PRESS],
  [
    "app/person/PageFacts.tsx",
    "(rovingRows(list).find((row) => !before.includes(row)) ?? after)?.focus();",
    PRESS,
  ],
  ["app/person/PersonPage.tsx", "field.focus();", PRESS],
  [
    "app/person/Reminder.tsx",
    'if (landed && focusFree(landed.closest("main"))) landed.focus();',
    RULE,
  ],
  ["app/routines/RoutinesPage.tsx", "run.focus();", PRESS],
  ["app/routines/RunNote.tsx", "?.focus({ preventScroll: true });", PRESS],
  [
    "app/routines/WeekStrip.tsx",
    'cardOf(run.of)?.querySelector<HTMLElement>("[data-roving]")?.focus();',
    PRESS,
  ],
  ["app/routines/WeekStrip.tsx", "markOf(box.current, to.run.key)?.focus();", PRESS],
  ["app/routines/SuggestedCard.tsx", "else addKey.current?.focus();", PRESS],
  ["app/routines/focus-on.ts", "given?.focus({ preventScroll: true });", RULE],
  ["app/routines/focus-on.ts", "else if (!given) main?.focus({ preventScroll: true });", RULE],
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
  ["app/shell/Palette.tsx", "back?.focus({ preventScroll: true });", PRESS],
  ["app/shell/Rail.tsx", "key.focus({ preventScroll: true });", FOLD_KEY],
  ["app/shell/RailMenus.tsx", "this.key?.focus({ preventScroll: true });", PRESS],
  ["app/shell/Shell.tsx", "if (main) main.focus({ preventScroll: true });", PRESS],
  [
    "app/shell/ShortcutsModal.tsx",
    "if (opener instanceof HTMLElement && opener.isConnected) opener.focus();",
    PRESS,
  ],
  ["app/shell/Updates.tsx", "box.current?.focus();", TAKEOVER],
  ["components/orb/use-reach.ts", "if (field) field.focus({ preventScroll: true });", PRESS],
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
  ["components/walk-grid.ts", "to.focus({ preventScroll: true });", PRESS],
  ["components/walk.tsx", "?.focus({ preventScroll: true });", FRAME],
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
  ["app/work/Noticed.tsx", "next?.focus({ preventScroll: true });", FRAME],
  ["app/work/WorkBox.tsx", "fieldRef.current?.focus();", PRESS],
  ["app/work/WorkBox.tsx", "fieldRef.current?.focus();", PRESS],
  ["app/work/WorkOverview.tsx", "(nearest ?? door)?.focus();", PRESS],
  ["app/work/WorkOverview.tsx", "el?.focus({ preventScroll: true });", FRAME],
  [
    "app/work/WorkOverview.tsx",
    'if (at.hasAttribute("data-work-door")) return door?.focus();',
    PRESS,
  ],
  ["app/work/WorkOverview.tsx", "to?.focus({ preventScroll: true });", PRESS],
  ["app/work/board/DealsBoard.tsx", "?.focus({ preventScroll: true }),", FRAME],
  ["app/work/lane-keys.ts", "to?.focus({ preventScroll: true });", PRESS],
  ["app/work/WorkPage.tsx", "?.focus({ preventScroll: true }),", FRAME],
  ["app/work/WorkPage.tsx", "el.focus({ preventScroll: true });", FRAME],
  ["app/work/WorkPage.tsx", "to?.focus();", PRESS],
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
  // The page's box: the cursor is in it as it opens, and the page has the keyboard as it goes.
  [
    "components/ask-float.tsx",
    "box.current?.querySelector<HTMLElement>(FIELDS)?.focus({ preventScroll: true });",
    STATE,
  ],
  [
    "components/ask-float.tsx",
    'document.querySelector<HTMLElement>("main")?.focus({ preventScroll: true });',
    PRESS,
  ],
  ["components/open-layer.tsx", "back.current?.focus();", PRESS],
  ["components/orb/orb-air.ts", "focused.focus({ preventScroll: true });", ORB_MOVED],
  [
    "components/orb/orb-air.ts",
    'one.querySelector("button")?.focus({ preventScroll: true });',
    ORB_OWED,
  ],
  ["components/page.tsx", "if (picked instanceof HTMLElement) picked.focus();", FRAME],
  ["components/ui/date-field.tsx", "chosen.focus();", PRESS],
  ["components/ui/dialog.tsx", "cancel.focus();", PRESS],
  ["components/ui/search-field.tsx", "row.focus();", PRESS],
  ["components/use-roving-list.ts", "to.focus();", PRESS],
  ["components/use-roving-list.ts", "row.focus({ preventScroll: true });", PRESS],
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
  ["app/approvals/edit-line.tsx", "Cc or Bcc on an email card, on the press that adds the line"],
  [
    "app/capsule/ComposeViews.tsx",
    "Ask Atlas about this selection, when Point-and-Chat opens after picking a screen region",
  ],
  ["app/calendar/MeetingGuests.tsx", "Find someone, as the invited drawer opens"],
  ["app/files/ReviewCommentsTray.tsx", "Comment note, when the user clicks to add a comment"],
  ["app/memory/MemoryEditors.tsx", "a line's words, on the user's press on them"],
  ["app/rolodex/AddPageSheet.tsx", "Name field, as Add person or company opens"],
  ["app/screen/BrowserBar.tsx", "Find in page field, on the user's Find press"],
  ["app/screen/ScreenPane.tsx", "Page prompt input, when a JS prompt modal opens"],
  ["app/meeting/MeetingIdentity.tsx", "Meeting name, on the user's press"],
  ["app/meeting/TranscriptTab.tsx", "a speaker's name, on the user's press"],
  ["app/memory/FileSections.tsx", "the fix field, on the user's Fix"],
  ["app/memory/FileSections.tsx", "the selling answer's edit, on the user's Edit"],
  ["app/session/RenameField.tsx", "Rename, on the user's Rename"],
  ["app/settings/BringingTab.tsx", "what Atlas noticed, on the user's Correct"],
  ["app/settings/StopTab.tsx", "why the user is stopping, on their Add a reason"],
  ["app/shell/Palette.tsx", "Search, as the palette opens on ⌘K"],
  [
    "app/where-atlas-runs/ConnectByCode.tsx",
    "Paste the connect code, as Welcome's Connect to another computer opens on the user's press",
  ],
];

const listed = FOCUS_CALLS.map(([file, call]) => `${file}: ${call}`).sort();

it("every .focus( in the renderer is behind the one rule or named and counted here", () => {
  const found = calls(/\.focus\(/);
  expect(found).toEqual(listed);
  expect(found.filter((call) => !call.startsWith("app/shell/keep-place.ts:"))).toHaveLength(139);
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
  expect(found).toHaveLength(4);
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
  expect(found).toHaveLength(18);
});
