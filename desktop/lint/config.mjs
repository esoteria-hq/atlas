// The desktop's lint as data: writes desktop/.oxlintrc.json, which `bun lint` reads.
//   node lint/config.mjs           write .oxlintrc.json
//   node lint/config.mjs --check   fail when .oxlintrc.json isn't what this writes (`bun run lint`)
// What it holds comes from data the desktop keeps (stored-values.json, the page folders), so it is
// written, not hand-edited. A later override replaces an earlier one's options for a rule, so each
// override of a restricted-* rule restates every list that covers its files.
/* global console, process */
import { execFileSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { LEFT_OFF } from "./left-off.mjs";

const DESKTOP = join(import.meta.dirname, "..");
const OUT = join(DESKTOP, ".oxlintrc.json");
/** Folders no lint reads: the packages, and the builds desktop/.gitignore lists. */
const SKIPPED = new Set(["node_modules", "out", "dist", ".vite", ".build", "bin", "obj"]);

/** Every value the desktop keeps across restarts and its one owner (desktop/AGENTS.md, One writer
 * per stored value). */
const STORED = JSON.parse(readFileSync(join(DESKTOP, "stored-values.json"), "utf8"));
const STORAGES = ["localStorage", "sessionStorage", "indexedDB"];
/** The owners' one way to read and write a plain kept string; theirs alone. */
const OWNERS_HELPER = "src/renderer/store/kept.ts";
const TIMERS_HELPER = "src/renderer/lib/timers.ts";
const RAW_TIMERS = [
  ["setTimeout", "`after(ms, run)`, `sleep(ms)` to await, or `useTimer()`/`oneTimer()` to restart"],
  ["setInterval", "`every(ms, run)`"],
  ["requestAnimationFrame", "`nextFrame(run)`"],
  ["requestIdleCallback", "`whenIdle(latest, run)`"],
  ["clearTimeout", "the cancel `after` returns, or a `OneTimer`'s `cancel`"],
  ["clearInterval", "the cancel `every` returns"],
  ["cancelAnimationFrame", "the cancel `nextFrame` returns"],
  ["cancelIdleCallback", "the cancel `whenIdle` returns"],
].map(([name, instead]) => [
  name,
  `${name}: use ${instead} from ${TIMERS_HELPER}, which hands back the cancel an effect ` +
    "returns and runs on the tests' fake clock.",
]);

/** The folders under app/ with a page.ts: the main window's pages (app/window-pages.ts). */
const APP = join(DESKTOP, "src/renderer/app");
const PAGE_FOLDERS = readdirSync(APP, { withFileTypes: true })
  .filter((entry) => entry.isDirectory() && existsSync(join(APP, entry.name, "page.ts")))
  .map((entry) => entry.name)
  .sort();

const EFFECT = "CallExpression[callee.name=/^use(Layout)?Effect$/]";
const EFFECT_READ =
  "This effect reads something and copies the answer into state: read it with useQuery " +
  "(api/plan.ts reads main through window.atlas that way), which owns loading, failing and a " +
  "read that lands after the page has gone; a value main changes later is invalidated on its event.";

// Where each kind of file is.
const TS = ["**/*.{ts,tsx,mts,cts}"];
const JS = ["**/*.{js,mjs,cjs,jsx}"];
const SHIPPED = ["src/**/*.{ts,tsx}", "web/**/*.{ts,tsx}", "preview/**/*.{ts,tsx}"];
const SHIPPED_TESTS = [
  "src/**/*.test.{ts,tsx}",
  "web/**/*.test.{ts,tsx}",
  "preview/**/*.test.{ts,tsx}",
];
const RENDERER = ["src/renderer/**/*.{ts,tsx}"];
const STORAGE_OWNERS = [OWNERS_HELPER, ...storageOwners()];
const EDGE_FILES = ["src/preload/edge.ts", "src/preload/edges/**/*.ts"];

/** @eslint/js's recommended rules and typescript-eslint's strict ones, as ESLint ran them on a
 * TypeScript file, options and all. */
const BASE = {
  "typescript/ban-ts-comment": ["error", { minimumDescriptionLength: 10 }],
  "typescript/no-array-constructor": "error",
  "typescript/no-duplicate-enum-values": "error",
  "typescript/no-dynamic-delete": "error",
  "typescript/no-empty-object-type": "error",
  "typescript/no-explicit-any": "error",
  "typescript/no-extra-non-null-assertion": "error",
  "typescript/no-extraneous-class": "error",
  "typescript/no-invalid-void-type": "error",
  "typescript/no-misused-new": "error",
  "typescript/no-namespace": "error",
  "typescript/no-non-null-asserted-nullish-coalescing": "error",
  "typescript/no-non-null-asserted-optional-chain": "error",
  "typescript/no-non-null-assertion": "error",
  "typescript/no-require-imports": "error",
  "typescript/no-this-alias": "error",
  "typescript/no-unnecessary-type-constraint": "error",
  "typescript/no-unsafe-declaration-merging": "error",
  "typescript/no-unsafe-function-type": "error",
  "typescript/no-unused-expressions": [
    "error",
    { allowShortCircuit: false, allowTaggedTemplates: false, allowTernary: false },
  ],
  "typescript/no-unused-vars": "error",
  "typescript/no-useless-constructor": "error",
  "typescript/no-wrapper-object-types": "error",
  "typescript/prefer-as-const": "error",
  "typescript/prefer-literal-enum-member": "error",
  "typescript/prefer-namespace-keyword": "error",
  "typescript/triple-slash-reference": "error",
  "typescript/unified-signatures": "error",
  "for-direction": "error",
  "no-async-promise-executor": "error",
  "no-case-declarations": "error",
  "no-compare-neg-zero": "error",
  "no-cond-assign": ["error", "except-parens"],
  "no-constant-binary-expression": ["error", { checkRelationalComparisons: false }],
  "no-constant-condition": ["error", { checkLoops: "allExceptWhileTrue" }],
  "no-control-regex": "error",
  "no-debugger": "error",
  "no-delete-var": "error",
  "no-dupe-else-if": "error",
  "no-duplicate-case": "error",
  "no-empty": ["error", { allowEmptyCatch: false }],
  "no-empty-character-class": "error",
  "no-empty-pattern": ["error", { allowObjectPatternsAsParameters: false }],
  "no-empty-static-block": "error",
  "no-ex-assign": "error",
  "no-extra-boolean-cast": "error",
  "no-fallthrough": ["error", { allowEmptyCase: false, reportUnusedFallthroughComment: false }],
  "no-global-assign": ["error", { exceptions: [] }],
  "no-invalid-regexp": "error",
  "no-irregular-whitespace": [
    "error",
    {
      skipComments: false,
      skipJSXText: false,
      skipRegExps: false,
      skipStrings: true,
      skipTemplates: false,
    },
  ],
  "no-loss-of-precision": "error",
  "no-misleading-character-class": ["error", { allowEscape: false }],
  "no-nonoctal-decimal-escape": "error",
  "no-octal": "error",
  "no-prototype-builtins": "error",
  "no-regex-spaces": "error",
  "no-self-assign": ["error", { props: true }],
  "no-shadow-restricted-names": ["error", { reportGlobalThis: true }],
  "no-sparse-arrays": "error",
  "no-unassigned-vars": "error",
  "no-unexpected-multiline": "error",
  "no-unsafe-finally": "error",
  "no-unsafe-optional-chaining": ["error", { disallowArithmeticOperators: false }],
  "no-unused-labels": "error",
  "no-unused-private-class-members": "error",
  "no-useless-assignment": "error",
  "no-useless-backreference": "error",
  "no-useless-catch": "error",
  "no-useless-escape": ["error", { allowRegexCharacters: [] }],
  "no-var": "error",
  "prefer-const": ["error", { destructuring: "any", ignoreReadBeforeAssign: false }],
  "prefer-rest-params": "error",
  "prefer-spread": "error",
  "preserve-caught-error": ["error", { requireCatchParameter: false }],
  "require-yield": "error",
  "use-isnan": ["error", { enforceForIndexOf: false, enforceForSwitchCase: true }],
  "valid-typeof": ["error", { requireStringLiterals: false }],
};

/** On JavaScript, @eslint/js's recommended rules that TypeScript's checker does for a .ts file,
 * and without the four typescript-eslint adds for TypeScript alone. */
const JS_RULES = {
  "constructor-super": "error",
  "getter-return": ["error", { allowImplicit: false }],
  "no-class-assign": "error",
  "no-const-assign": "error",
  "no-dupe-args": "error",
  "no-dupe-class-members": "error",
  "no-dupe-keys": "error",
  "no-func-assign": "error",
  "no-import-assign": "error",
  "no-new-native-nonconstructor": "error",
  "no-obj-calls": "error",
  "no-redeclare": ["error", { builtinGlobals: true }],
  "no-setter-return": "error",
  "no-this-before-super": "error",
  "no-undef": ["error", { typeof: false }],
  "no-unreachable": "error",
  "no-unsafe-negation": ["error", { enforceForOrderingRelations: false }],
  "no-with": "error",
  "no-var": "off",
  "prefer-const": "off",
  "prefer-rest-params": "off",
  "prefer-spread": "off",
};

/** The rules of the typescript-best-practices skill that a tool can check, on shipped code (tests
 * may cast their fixtures): no unchecked casts or `any` flowing in, and a switch on a union names
 * every case, so a new variant fails here instead of falling into a default. */
const TYPED = {
  "typescript/no-unsafe-type-assertion": "error",
  "typescript/no-unnecessary-type-assertion": "error",
  "typescript/consistent-type-assertions": [
    "error",
    { assertionStyle: "as", objectLiteralTypeAssertions: "never" },
  ],
  "typescript/switch-exhaustiveness-check": [
    "error",
    { considerDefaultExhaustiveForUnions: false, requireDefaultForNonUnion: false },
  ],
  "typescript/no-unsafe-assignment": "error",
  "typescript/no-unsafe-member-access": "error",
  "typescript/no-unsafe-argument": "error",
  "typescript/no-unsafe-call": "error",
  "typescript/no-unsafe-return": "error",
};

/** eslint-plugin-react-hooks's recommended rules, React's compiler's among them. */
const HOOKS = {
  "react/rules-of-hooks": "error",
  "react/exhaustive-deps": "warn",
  "react/static-components": "error",
  "react/use-memo": "error",
  "react/preserve-manual-memoization": "error",
  "react/incompatible-library": "warn",
  "react/immutability": "error",
  "react/globals": "error",
  "react/refs": "error",
  "react/set-state-in-effect": "error",
  "react/error-boundaries": "error",
  "react/purity": "error",
  "react/set-state-in-render": "error",
  "react/unsupported-syntax": "warn",
  "react/config": "error",
  "react/gating": "error",
};

/** Effects synchronise with something outside React. One that copies or derives state is computed
 * in render; one that reads something and copies the answer into state reads it with useQuery
 * (react.dev, "You Might Not Need an Effect"). The plugin's rules on passing data to a parent and
 * on effects as event handlers stay off: here they flag effects that hear an outside change (a
 * refetch, a subscription, an arrival's toast), five findings of six. */
const NOT_NEEDED_EFFECTS = Object.fromEntries(
  [
    "no-derived-state",
    "no-chain-state-updates",
    "no-adjust-state-on-prop-change",
    "no-reset-all-state-on-prop-change",
    "no-external-store-subscription",
    "no-initialize-state",
  ].map((rule) => [`react-you-might-not-need-an-effect/${rule}`, "error"]),
);

// The selector lists, each run under a plugin name of its own (lint/restricted-syntax.mjs).

/** Atlas writes its dates and numbers in a language the code names, US English ("Wed, Oct 15",
 * "1,000") unless a place means another, never the computer's, so the app reads the same on every
 * Mac and its tests pass on a developer's Mac set to English (India) as on CI. Reading
 * the computer's time zone (`Intl.DateTimeFormat().resolvedOptions().timeZone`) is not formatting
 * and stays allowed. */
const LOCALES = [
  "CallExpression[callee.property.name=/^toLocale(Date|Time)?String$/]",
  ":matches(CallExpression, NewExpression)[callee.object.name='Intl']" +
    ":not(MemberExpression[property.name='resolvedOptions'] > .object)",
]
  .flatMap((call) => [
    `${call}[arguments.length=0]`,
    // The type first: a missing argument's name reads as the string "undefined" too.
    `${call}[arguments.0.type='Identifier'][arguments.0.name='undefined']`,
    `${call}[arguments.0.type='ArrayExpression'][arguments.0.elements.length=0]`,
  ])
  .map((selector) => ({
    selector,
    message:
      "This formats a date or number in the computer's language, so an English (India) " +
      'Mac prints "15 Oct" where the app says "Oct 15": name the language, "en-US", as ' +
      "first argument.",
  }));

/** Every Not now's toast carries Undo, which brings the card back now: it goes through
 * toastSetAside, never a bare toast of the set-aside words. */
const SET_ASIDE = [
  {
    selector:
      "CallExpression[callee.name=/^toast(WithUndo)?$/] > CallExpression[callee.name='setAsideWords']",
    message:
      "A set-aside toast carries Undo: call toastSetAside(untilAt, zone, bringBack) " +
      "(app/cards/set-aside-toast.ts), bringBack being the same card's back_now.",
  },
];

/** React's compiler memoizes every renderer component and hook (tests/react-compiler.ts
 * fails a file it can't compile), so a hand-written useMemo or useCallback is noise. */
const MEMOS = [
  "ImportDeclaration[source.value='react'] > ImportSpecifier[imported.name=/^use(Memo|Callback)$/]",
  "MemberExpression[object.name='React'][property.name=/^use(Memo|Callback)$/]",
].map((selector) => ({
  selector,
  message:
    "React's compiler keeps values and functions the same between renders here " +
    "(tests/react-compiler.ts): write the plain value or function, not useMemo or " +
    "useCallback. One a memoized child needs kept while what's around it changes comes " +
    "from a module-level factory (app/session/ReplyWords.tsx, openerOf).",
}));

const EFFECT_READS = [
  `${EFFECT}:has(CallExpression[callee.property.name='then'] CallExpression[callee.name=/^set[A-Z]/])`,
  `${EFFECT}:has(CallExpression[callee.property.name='then'] > Identifier[name=/^set[A-Z]/])`,
].map((selector) => ({ selector, message: EFFECT_READ }));

/** A failed read isn't asked again on a timer: the page says it failed, with Try again. A query's
 * options (an argument of a query hook or factory, an object holding a queryKey, queryFn or
 * retryDelay, or one spreading `kept` or `followed(...)`) set no `retry` but false, no object sets
 * a `refetchInterval`, and `followed` is handed no timer, except in READS_AGAIN's files. */
const QUERY_OPTIONS =
  "ObjectExpression:matches(" +
  "CallExpression[callee.name=/^(useQuery|useInfiniteQuery|useSuspenseQuery|queryOptions|infiniteQueryOptions)$/] > ObjectExpression, " +
  ":has(> Property[key.name=/^(queryKey|queryFn|retryDelay)$/]), " +
  ":has(> SpreadElement[argument.name='kept']), " +
  ":has(> SpreadElement[argument.callee.name='followed']))";
const QUERY_READS = [
  `${QUERY_OPTIONS} > Property[key.name='retry']:not([value.type='Literal'][value.raw='false'])`,
  "ObjectExpression > Property[key.name='refetchInterval']",
  "CallExpression[callee.name='followed'][arguments.1]:not([arguments.1.type='Literal'][arguments.1.raw='false'])",
].map((selector) => ({
  selector,
  message:
    "A failed read isn't asked again on a timer: leave retry and refetchInterval out, and show " +
    "the failure with Try again (ReadFailed, components/page.tsx). A read that follows something " +
    "changing (a running task) or retries on purpose adds its file to READS_AGAIN in " +
    "lint/config.mjs, saying why, and its view says when it may be out of date (useOutOfDate " +
    "and OutOfDateNote, components/out-of-date.tsx).",
}));
/** The files whose reads are asked again on purpose, and why. */
const READS_AGAIN = {
  "src/renderer/api/read-again.ts":
    "asks a read Atlas never answered (a dropped connection) again three times, 1, 2 and 4 s apart",
  "src/renderer/api/files.ts": "asks for a file's PDF again while the engine still draws its pages",
  "src/renderer/api/meeting.ts":
    "follows an open meeting while what was recorded lands, until a read fails",
  "src/renderer/api/coding-jobs.ts": "follows a coding job's steps while it is under way",
  "src/renderer/api/chat-extras.ts": "follows the chats' marks, which change as Atlas works",
  "src/renderer/api/documents.ts": "follows the documents while Atlas writes briefs",
  "src/renderer/api/first-discovery.ts": "follows the first discovery until it ends",
  "src/renderer/api/invite.ts": "follows who joins through the invite while it is shown",
  "src/renderer/api/plan.ts": "follows the Plan the gateway changes (a payment, a trial's end)",
  "src/renderer/api/starters.ts": "follows the starters while Atlas writes them",
  "src/renderer/api/teaching.ts": "follows a demonstration while it records, until a read fails",
  "src/renderer/api/followed-pages.ts":
    "reads a followed page on its own timer until the engine says it follows that page",
  "src/renderer/api/executions.ts":
    "follows the cards every second until the engine follows them, and tries a failed read " +
    "again with backoff rather than wait for the engine's next naming",
  "src/renderer/api/meetings.ts":
    "follows a month the engine doesn't follow every 30 s while it shows, and this month until " +
    "the engine follows the calendar",
  "src/renderer/api/health.ts":
    "follows the model while it is off, every minute, from an engine that doesn't name the model",
  "src/renderer/api/financial.ts": "follows the money every 30 s until the engine follows it",
  "src/renderer/api/routines.ts":
    "follows the routines (every 4 s while a run lands, else 5 min) until the engine follows them",
  "src/renderer/app/session/use-tasks.ts": "follows a chat's tasks, every second while one runs",
  "src/renderer/app/session/TaskCosts.tsx": "follows a task's spending, until a read fails",
  "src/renderer/app/session/TaskTodos.tsx": "follows a task's to-do list, until a read fails",
  "src/renderer/app/meeting/MeetingTaskProgress.tsx":
    "follows a meeting's chat as Atlas starts it, until a read fails",
  "src/renderer/app/connectors/SourceMonitoring.tsx":
    "follows a connected app's monitoring, until a read fails",
  "src/renderer/app/work/board/RunningBar.tsx": "follows a running task on the board",
  "src/renderer/api/prospect-lists.ts": "follows a list while Atlas fills a column of it",
  "src/renderer/api/speech.ts":
    "follows a speech model's download every half second while it runs, until a read fails",
  "src/renderer/app/approvals/SetAsideCards.tsx":
    "follows the cards set aside, which come back on their own when their time is up",
  "src/renderer/app/trail/Watching.tsx": "follows the sources' health",
  "src/renderer/app/files/DocPane.tsx":
    "follows a Doc Atlas changes while it is open, until a read fails",
  "src/renderer/app/files/CanvasFrame.tsx":
    "follows a Canvas a follow-up rewrites while it is open, until a read fails",
  "src/renderer/app/shell/Banners.tsx":
    "follows why Atlas on this computer didn't start while it can't be reached",
};

/** Main tells a window on its edge's event, so renaming the event there can't strand a sender. */
const EDGE_SENDS = [
  "CallExpression[callee.property.name='send'][callee.object.property.name='webContents']",
  "CallExpression[callee.property.name='send'][arguments.0.type='Literal'][arguments.0.value=/:/]:not([callee.object.property.name='webContents'])",
].map((selector) => ({
  selector,
  message:
    "Tell a window with tell(contents, <its edge's event>, value) (src/main/answer.ts), " +
    "the event taken from its edge under src/preload/edges/ (updatesEdge.part.onState), " +
    "never by the channel's name.",
}));

/** A renderer test's waits all give up when Testing Library's do (dom-setup.ts), and vitest's
 * `vi.waitFor` takes no shared default: under load its one second runs out before the window's
 * next read. */
const TEST_WAITS = [
  {
    selector: "CallExpression[callee.object.name='vi'][callee.property.name='waitFor']",
    message:
      "vi.waitFor gives up after one second: use `eventually` (tests/renderer/eventually.ts), " +
      "which waits as long as Testing Library's findBy and waitFor do.",
  },
];

// One writer per stored value: only a value's owner (stored-values.json) touches the browser's
// storage; everything else goes through that owner's hook and commands.
const STORAGE_GLOBALS = STORAGES.map((name) => ({ name, message: storedMessage(name) }));
/** On any object, however it was reached (`w.localStorage`, `(window as Window)…`,
 * `document.defaultView?.localStorage`, `x["sessionStorage"]`), or taken apart by name. */
const STORAGE_SYNTAX = [
  ...STORAGES.flatMap((name) => [
    {
      selector: `MemberExpression[property.name='${name}'], MemberExpression[property.value='${name}']`,
      message: storedMessage(name),
    },
    { selector: `ObjectPattern > Property[key.name='${name}']`, message: storedMessage(name) },
  ]),
  {
    selector: "ImportDeclaration[source.value=/(^|\\/)store\\/kept$|^\\.\\/kept$/]",
    message: storedMessage("localStorage"),
  },
];

/** Timers: one helper sets them all (src/renderer/lib/timers.ts), so each is cancelled with what
 * set it and runs on the tests' fake clock. The orb's ticker draws from the frame's own
 * timestamp. */
const TIMER_GLOBALS = RAW_TIMERS.map(([name, message]) => ({ name, message }));
const TIMER_PROPERTIES = ["window", "globalThis", "self"].flatMap((object) =>
  RAW_TIMERS.map(([property, message]) => ({ object, property, message })),
);
const TIMER_EXEMPT = [TIMERS_HELPER, "src/renderer/components/orb/atlas-orb.js"];

/** An edge builds into the renderer's program, which has no process. */
const EDGE_PROCESS = [
  {
    name: "process",
    message:
      "An edge builds into the renderer's program, which has no process: a custom part reads pipe.platform.",
  },
];

/** The microphone's switch is read in one place, which answers on Linux too, where Electron has
 * no such call (the tray's read threw on every Linux run, 2026-11-09). */
const MICROPHONE_PROPERTIES = [
  {
    object: "systemPreferences",
    property: "getMediaAccessStatus",
    message: "Read it with microphoneStatus() (src/main/mic-ask.ts): Linux has no such call.",
  },
];

// Imports, each list a set of `paths` and `patterns`.

/** The renderer never touches Node or Electron; everything goes through window.atlas. */
const RENDERER_WORLDS = worlds(
  "The renderer runs in a web page: do Node's work in src/main and reach it through " +
    "window.atlas (its shape and channels: a file under src/preload/edges/).",
  "Only main and the preload import Electron: ask main through window.atlas (its shape " +
    "and channels: a file under src/preload/edges/).",
);
/** An edge builds into main, the preload and the renderer's program, so it touches no one's
 * world: a custom part reaches Electron through its Pipe. */
const EDGE_WORLDS = worlds(
  "An edge builds into the renderer's program too: leave the Node call to main, which " +
    "answers the edge with answer() (src/main/answer.ts).",
  "An edge builds into the renderer's program too: a custom part reaches Electron through " +
    "the Pipe it is given (src/preload/edge.ts, custom).",
);
/** What main and the renderer share builds into both, so it touches neither's world. */
const SHARED_WORLDS = worlds(
  "src/shared builds into both main and the renderer, which has no Node: take what it " +
    "needs from Node as a parameter, and leave the Node call to main.",
  "src/shared builds into both main and the renderer, which has no Electron: take what " +
    "it needs from Electron as a parameter, and leave the Electron call to main.",
);
/** Icons are icon.tsx's set; shadcn's registry components arrive importing lucide. */
const ICONS = {
  patterns: [
    {
      group: [
        "lucide",
        "lucide-react",
        "lucide-react/*",
        "react-icons",
        "react-icons/*",
        "@heroicons/*",
        "@radix-ui/react-icons",
        "@tabler/icons-react",
      ],
      message:
        "Icons are old Atlas's set: draw one with Icon (src/renderer/components/icon.tsx), " +
        "adding its path to PATHS there when it is new.",
    },
  ],
};
/** What a window and main say to each other is declared once, in its edge: only answer() and the
 * preload speak Electron's IPC, over the edges' channels. */
const EDGE_IPC = {
  paths: [
    {
      name: "electron",
      // A default or namespace import reaches ipcMain too (electron.ipcMain).
      importNames: ["ipcMain", "ipcRenderer", "default"],
      message:
        "Only answer() (src/main/answer.ts) and the preload (src/preload/index.ts) use " +
        "Electron's IPC: declare the call in its feature's edge under src/preload/edges/ " +
        "and answer it with answer(edge, { member: handler }), or tell a window with tell(). " +
        'Import the other names you use by name (import { app } from "electron").',
    },
  ],
};
/** An edge's values build only into the preload; the renderer reaches them as window.atlas. */
const EDGE_TYPES = {
  patterns: [
    {
      group: ["**/preload/edge", "**/preload/edges/*"],
      allowTypeImports: true,
      message:
        "The renderer takes only an edge's types (import type): what it builds is " +
        "window.atlas, which the preload makes from it.",
    },
  ],
};
/** A page folder (app/<page>/, found by its page.ts) is used by another page only through its
 * index.ts, so what a page offers the rest of the window is one short list. */
const PAGE_FOLDER_IMPORTS = {
  patterns: PAGE_FOLDERS.map((page) => ({
    regex: `^(?:(?:\\.\\./)+|@renderer/app/)${page}/(?!index$).+`,
    message:
      `${page}/ is a page folder: import from src/renderer/app/${page}/index.ts (as ` +
      `"../${page}"), exporting there what you need, never from the files inside it.`,
  })),
};

const config = {
  plugins: [
    "eslint",
    "typescript",
    "react",
    "react-perf",
    "jsx-a11y",
    "import",
    "node",
    "oxc",
    "promise",
    "unicorn",
    "vitest",
  ],
  jsPlugins: [
    "./lint/page-effects.mjs",
    "./lint/ui-looks.mjs",
    "./lint/you-might-not-need-an-effect.mjs",
    "./lint/hidden-consoles.mjs",
    "./lint/tests.mjs",
    ...["locales", "set-aside", "memos", "effect-reads", "edges", "query-reads"].map((name) => ({
      name,
      specifier: "./lint/restricted-syntax.mjs",
    })),
  ],
  categories: {
    correctness: "off",
    suspicious: "off",
    pedantic: "off",
    perf: "off",
    style: "off",
    restriction: "off",
    nursery: "off",
  },
  options: { typeAware: true },
  ignorePatterns: [
    "out/**",
    "dist/**",
    "native/**",
    "preview/dist/**",
    "preview/.vite/**",
    "web/dist/**",
    "web/.vite/**",
    // Another project's code, copied in whole (THIRD_PARTY_NOTICES.md): its own style, not ours.
    "lint/you-might-not-need-an-effect.mjs",
  ],
  rules: BASE,
  overrides: [
    { files: JS, rules: JS_RULES },
    { files: TS, rules: { "locales/no-restricted-syntax": ["error", ...LOCALES] } },
    { files: SHIPPED, rules: TYPED },
    {
      files: ["**/*.test.{ts,tsx}", "src/contract/generated.ts", "**/vite.config.ts"],
      rules: off(TYPED),
    },
    {
      files: RENDERER,
      rules: {
        ...HOOKS,
        ...NOT_NEEDED_EFFECTS,
        "page-effects/no-effect-wrapper": "error",
        "set-aside/no-restricted-syntax": ["error", ...SET_ASIDE],
        "memos/no-restricted-syntax": ["error", ...MEMOS],
        "effect-reads/no-restricted-syntax": ["error", ...EFFECT_READS],
        "query-reads/no-restricted-syntax": ["error", ...QUERY_READS],
      },
    },
    { files: Object.keys(READS_AGAIN), rules: { "query-reads/no-restricted-syntax": "off" } },
    {
      files: ["src/renderer/app/cards/set-aside-toast.ts"],
      rules: { "set-aside/no-restricted-syntax": "off" },
    },
    { files: ["src/renderer/app/**/*.{ts,tsx}"], rules: { "page-effects/no-new-effect": "error" } },
    {
      files: ["src/renderer/**/*.tsx", "web/**/*.tsx", "preview/**/*.tsx"],
      rules: { "ui-looks/layout-only": "error", "ui-looks/raw-control": "error" },
    },
    { files: ["src/renderer/components/ui/**/*.tsx"], rules: { "ui-looks/raw-control": "off" } },
    {
      files: ["src/main/**/*.ts"],
      rules: { "edges/no-restricted-syntax": ["error", ...EDGE_SENDS] },
    },
    { files: ["src/main/answer.ts"], rules: { "edges/no-restricted-syntax": "off" } },
    { files: ["src/main/**/*.ts"], rules: { "hidden-consoles/windows-hide": "error" } },
    // Its Windows check flashes a console during an update; its fix belongs to the update's work.
    { files: ["src/main/update-identity.ts"], rules: { "hidden-consoles/windows-hide": "off" } },
    // It runs on Linux alone, which opens no console.
    { files: ["src/main/appimage.ts"], rules: { "hidden-consoles/windows-hide": "off" } },

    {
      files: ["tests/**/*.{ts,tsx}"],
      rules: { "tests/wait-reads-at-once": "error", "tests/typing-fakes-the-date": "error" },
    },

    // no-restricted-syntax, built in: the storage selectors on shipped code, the waits in tests.
    { files: ["tests/**/*.tsx"], rules: { "no-restricted-syntax": ["error", ...TEST_WAITS] } },
    { files: SHIPPED, rules: { "no-restricted-syntax": ["error", ...STORAGE_SYNTAX] } },
    { files: [...SHIPPED_TESTS, ...STORAGE_OWNERS], rules: { "no-restricted-syntax": "off" } },

    // no-restricted-globals: storage on shipped code, the raw timers in the renderer, process in
    // an edge (which, as ESLint ran it, replaces the storage list there).
    { files: SHIPPED, rules: { "no-restricted-globals": ["error", ...STORAGE_GLOBALS] } },
    { files: [...SHIPPED_TESTS, ...STORAGE_OWNERS], rules: { "no-restricted-globals": "off" } },
    {
      files: RENDERER,
      rules: { "no-restricted-globals": ["error", ...STORAGE_GLOBALS, ...TIMER_GLOBALS] },
    },
    {
      files: ["src/renderer/**/*.js", "src/renderer/**/*.test.{ts,tsx}", ...rendererOwners()],
      rules: { "no-restricted-globals": ["error", ...TIMER_GLOBALS] },
    },
    { files: [TIMERS_HELPER], rules: { "no-restricted-globals": ["error", ...STORAGE_GLOBALS] } },
    { files: [TIMER_EXEMPT[1]], rules: { "no-restricted-globals": "off" } },
    { files: EDGE_FILES, rules: { "no-restricted-globals": ["error", ...EDGE_PROCESS] } },

    // no-restricted-properties: the raw timers in the renderer, the microphone's switch in main.
    {
      files: ["src/renderer/**/*.{ts,tsx,js}"],
      rules: { "no-restricted-properties": ["error", ...TIMER_PROPERTIES] },
    },
    { files: TIMER_EXEMPT, rules: { "no-restricted-properties": "off" } },
    {
      files: ["src/main/**/*.ts"],
      rules: { "no-restricted-properties": ["error", ...MICROPHONE_PROPERTIES] },
    },
    { files: ["src/main/mic-ask.ts"], rules: { "no-restricted-properties": "off" } },

    // no-restricted-imports: each override restates every list that covers its files.
    { files: ["web/**/*.{ts,tsx}", "preview/**/*.{ts,tsx}"], rules: imports(ICONS) },
    { files: RENDERER, rules: imports(RENDERER_WORLDS, ICONS, EDGE_TYPES) },
    {
      files: PAGE_FOLDERS.map((page) => `src/renderer/app/${page}/**/*.{ts,tsx}`),
      rules: imports(RENDERER_WORLDS, ICONS, EDGE_TYPES, PAGE_FOLDER_IMPORTS),
    },
    { files: ["src/main/**/*.ts", "src/preload/*.ts"], rules: imports(EDGE_IPC) },
    { files: ["src/main/answer.ts", "src/preload/index.ts"], rules: imports() },
    { files: ["src/preload/edge.ts"], rules: imports(EDGE_WORLDS, EDGE_IPC) },
    { files: ["src/preload/edges/**/*.ts"], rules: imports(EDGE_WORLDS) },
    { files: ["src/shared/**/*.ts"], rules: imports(SHARED_WORLDS) },
    ...declaredGlobals(),
  ],
};

turnOnTheRest(config);

// Laid out as `bun fmt` lays it out, so the format check passes it as written.
const text = execFileSync("bun", ["fmt", "--stdin-filepath", ".oxlintrc.json"], {
  cwd: DESKTOP,
  encoding: "utf8",
  input:
    "// Written by lint/config.mjs (`node lint/config.mjs`): change that, not this.\n" +
    JSON.stringify(config),
  maxBuffer: 16 * 1024 * 1024,
});
if (process.argv.includes("--check")) {
  const now = existsSync(OUT) ? readFileSync(OUT, "utf8") : "";
  if (now !== text) {
    console.error(
      "lint: .oxlintrc.json isn't what lint/config.mjs writes (its data changed: " +
        "stored-values.json, a page folder): run `node lint/config.mjs` in desktop/.",
    );
    process.exit(1);
  }
} else writeFileSync(OUT, text);

/** Every built-in rule `bun lint` has that nothing above sets and LEFT_OFF doesn't name goes on, as
 * an error: a rule is off only with a reason. Fails on a LEFT_OFF entry `bun lint` doesn't have. */
function turnOnTheRest(into) {
  const listed = execFileSync("bun", ["lint", "--no-script", "--rules", "--format", "json"], {
    cwd: DESKTOP,
    encoding: "utf8",
    maxBuffer: 64 * 1024 * 1024,
  });
  // Each rule's name as LEFT_OFF writes it, and as the config does (a core rule bare).
  const all = JSON.parse(listed)
    .filter((rule) => rule.modes.includes("oxlint") && !rule.deprecated)
    .map((rule) => [
      `${rule.scope}/${rule.value}`,
      rule.scope === "eslint" ? rule.value : `${rule.scope}/${rule.value}`,
    ]);
  const known = new Set(all.map(([named]) => named));
  const stale = Object.keys(LEFT_OFF).filter((named) => !known.has(named));
  if (stale.length) {
    console.error(`lint: LEFT_OFF names rules bun lint doesn't have: ${stale.join(", ")}`);
    process.exit(1);
  }
  const set = new Set(Object.keys(into.rules));
  for (const override of into.overrides)
    for (const name of Object.keys(override.rules ?? {})) set.add(name);
  for (const [named, name] of all)
    if (!set.has(name) && !set.has(named) && !(named in LEFT_OFF)) into.rules[name] = "error";
}

/** The globals each JavaScript file names in its own `/* global a, b *\/` comment, which no-undef
 * lets it use. `bun lint` doesn't read the comment, so the file gets an override saying the same. */
function declaredGlobals() {
  const found = [];
  const walk = (dir) => {
    for (const entry of readdirSync(join(DESKTOP, dir), { withFileTypes: true })) {
      const path = dir ? `${dir}/${entry.name}` : entry.name;
      if (entry.isDirectory()) {
        if (!SKIPPED.has(entry.name) && !path.startsWith("native")) walk(path);
      } else if (/\.(js|mjs|cjs)$/.test(entry.name)) {
        const text = readFileSync(join(DESKTOP, path), "utf8");
        const names = [...text.matchAll(/\/\*\s*globals?\s+([^*]+)\*\//g)].flatMap((match) =>
          match[1]
            .split(",")
            .map((name) => name.trim().split(":")[0])
            .filter(Boolean),
        );
        if (names.length)
          found.push({
            files: [path],
            globals: Object.fromEntries(names.sort().map((name) => [name, "readonly"])),
          });
      }
    }
  };
  walk("");
  return found.sort((a, b) => a.files[0].localeCompare(b.files[0]));
}

function off(rules) {
  return Object.fromEntries(Object.keys(rules).map((name) => [name, "off"]));
}

/** One no-restricted-imports setting holding every list given; none turns it off. */
function imports(...lists) {
  if (!lists.length) return { "no-restricted-imports": "off" };
  return {
    "no-restricted-imports": [
      "error",
      {
        paths: lists.flatMap((list) => list.paths ?? []),
        patterns: lists.flatMap((list) => list.patterns ?? []),
      },
    ],
  };
}

function worlds(nodeMessage, electronMessage) {
  return {
    patterns: [
      { group: ["node:*", "fs", "path", "child_process", "os"], message: nodeMessage },
      { group: ["electron", "electron/*"], message: electronMessage },
    ],
  };
}

function storageOwners() {
  return [
    ...new Set(STORED.values.filter((value) => value.in !== "file").map((value) => value.owner)),
  ].sort();
}

function rendererOwners() {
  return STORAGE_OWNERS.filter((file) => file.startsWith("src/renderer/"));
}

/** The fix, named: the owners of what is kept there, each with its keys, and where a new one goes. */
function storedMessage(storage) {
  const keys = new Map();
  for (const value of STORED.values.filter((each) => each.in === storage))
    keys.set(value.owner, [
      ...(keys.get(value.owner) ?? []),
      value.key + (value.prefix ? "*" : ""),
    ]);
  const owners = [...keys].map(([owner, named]) => `${owner} (${named.join(", ")})`).join("; ");
  return (
    `Only a stored value's owner touches ${storage}: use its owner's hook and commands. ` +
    `Owners: ${owners}. A new value gets its own module in src/renderer/store/ (which may keep ` +
    `a plain string through ${OWNERS_HELPER}) and an entry in stored-values.json naming that ` +
    "module its owner."
  );
}
