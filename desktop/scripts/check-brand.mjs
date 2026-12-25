#!/usr/bin/env node
// Holds the desktop to the esoteria brand (v6.6): the brand audit's rules as checks a run can fail.
// Two modes.
//
// Source (default): reads desktop/src and the brand files the app ships.
//   colour     every hex and rgb() colour in the renderer is a brand value; the files that hold
//              others today are pinned to their count (one more fails)
//   retired    no retired colour (green, teal, cyan, amber) and no Tailwind palette colour anywhere
//              under desktop/src
//   meaning    plum (`work`) classes, and the warning colour (`warn`: something Atlas tried that
//              did not go, a caution before a yes that spends or sends to many), only where named;
//              ice and ember (`grow`, `save`) only where a file draws money
//   glass      `backdrop-*` blur only on what floats (pinned files)
//   type       every font-family named in the renderer's CSS is Hanken Grotesk or the system mono
//   words      no em dash and no emoji in a string or JSX text in the renderer
//   files      each brand image the app ships equals the brand kit's file, or the file the
//              script it names drew (sha256 in scripts/brand-kit.json; with --kit
//              <brand-assets folder>, the kit is read too)
//   rail       the rail's head draws the lockup and never sets "Atlas" as text
//   contrast   the faintest text (ink-3) holds 4.5:1 on every fill it is drawn on
//
// Live (--live <url>...): opens each page in headless Chrome (playwright-core) at 1280x800 and
// 840x560 and fails on: a computed font family that is not Hanken Grotesk (code views may use
// mono); a computed text or background colour outside the app's tokens; plum outside a working
// orb or a working line; a Grow or Save colour on text that is not money; a coloured figure
// outside `[data-figure-display]`; `backdrop-filter` inside `main`; an em dash or emoji in a
// text node; the text "Atlas" in the rail's head; a brand image drawn more than 1% off its
// file's proportions, either way.
//
// Every rule was shown to see before it was trusted: one planted violation each, failing, then
// passing once removed. Usage, from desktop/ or the repo root:
//   node scripts/check-brand.mjs [--kit <dir>] [--src <dir>]
//   node scripts/check-brand.mjs --live http://127.0.0.1:5197/ [more urls] [--walk]
/* global console, process, document, getComputedStyle, fetch */
import { createHash } from "node:crypto";
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join, posix, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

const desktop = join(dirname(fileURLToPath(import.meta.url)), "..");
const args = process.argv.slice(2);
const flag = (name) => {
  const at = args.indexOf(name);
  return at < 0 ? null : (args[at + 1] ?? null);
};
const src = flag("--src") ?? join(desktop, "src");
const renderer = join(src, "renderer");

/** Brand v6.6 colours (Light-Paper, Obsidian Void, Ruling 26 Ice/Ember, Obsidian variant,
 * and black for shadows). */
export const BRAND = new Set(
  "121117 f3f2f4 09090d ffffff 3f3d46 65626d e2e0e6 edebf0 8f8b99 a4a1ad c9c6d0 181720 272531 5b2a63 a970b6 68c4ff ff8a3d e23d28 ff5a44 b4361f 000000 0e0e13 8e8b97 66636e 08080a 0d0d0f 151518 1e1e21 2a2a2e f4f4f5 bebec4 909096 68686d".split(
    " ",
  ),
);

/** Brand v6.6 explicitly retired/banned hex tokens (never emit in code or design). */
export const BANNED = new Set(
  "2d8fe0 e8a838 b87514 38b6ff 6e56cf 0d1117 f4efea 2440ff 5a1f22 15803d 4ade80".split(" "),
);

// Files that hold colours outside the palette today, each pinned to its count: a provider's
// mark keeps its owner's colours; main-window.css holds the app's tokens. A new colour fails.
const COLOUR_AS_IS = new Map([
  // Google (4), Microsoft (4), Claude (1), and Gemini (4) official brand mark colours.
  ["renderer/components/provider-mark.tsx", 13],
  ["renderer/components/orb/atlas-orb.js", 1],
  ["renderer/app/capsule/sheet.css", 1],
  ["renderer/app/files/pdf-preview.css", 1],
  // Official Atlas dot-globe SVG mark verbatim from atlas/gateway/brand.py (#5A1F22 logo dots).
  ["main/sign-in-relay-page.ts", 0],
]);

// Retired hues are banned everywhere, including Canvas themes.
const RETIRED_AS_IS = new Set();

// No string holds an emoji or a typed star (a rating says "Rated 4.6"; Fable 2026-11-13).
const WORDS_AS_IS = new Map();

// Meaning colours, by token, and the files allowed to use each, with how many uses.
const MEANING = {
  // Plum is Atlas working and nothing else (Fable 2026-11-13): each use names what Atlas is doing.
  // A work colour anywhere else fails, a soft fill included (live: any element whose text or fill is
  // plum outside [data-working] or a working dot light).
  work: new Map([
    // A working card's pill ("Sending…", "Retrying in …").
    ["renderer/components/card-state.tsx", 2],
    // The side pane's dot light while Atlas works on what it shows.
    ["renderer/app/side-pane/SidePane.tsx", 1],
    // A brief Atlas is drafting, on the day rail and the meeting's brief tab.
    ["renderer/app/calendar/DayRail.tsx", 1],
    ["renderer/app/meeting/BriefTab.tsx", 1],
    // A list column Atlas is filling in: its line and its words.
    ["renderer/app/work/board/ListView.tsx", 2],
    // The same column's words on its list's tile.
    ["renderer/app/work/board/FilledListTile.tsx", 1],
    // A run Atlas is on, on an area's page and its card on the Work page: its pill and its bar.
    ["renderer/app/work/board/RunningBar.tsx", 4],
    // A piece Atlas is making.
    ["renderer/app/make/MakingTile.tsx", 1],
    // What a step waits on while Atlas works.
    ["renderer/app/session/StepLine.tsx", 1],
    // The cloud computer busy.
    ["renderer/app/session/CloudComputerEntry.tsx", 1],
    // The working dot light itself.
    ["renderer/components/ui/paper.css", 1],
    // An update downloading: plum only while it moves; finished or waiting is ink (Fable).
    ["renderer/app/shell/Updates.tsx", 1],
    // The rail's update card's bar while it downloads, as the too-old notice's.
    ["renderer/app/shell/UpdateCard.tsx", 1],
    // A local model downloading in Settings (Speech, Search): its bar while it moves, as an
    // update's.
    ["renderer/app/settings/provider-card.tsx", 1],
    // An active shipment out for delivery: plum on the in-motion progress step only.
    ["renderer/app/cards/ShipmentCard.tsx", 1],
    // A teammate actively coding in Atlas Code: plum label in the rail and folded Team menu.
    ["renderer/app/teammates/RailTeam.tsx", 1],
    // A teammate actively coding in Atlas Code: plum status pill in the chat header.
    ["renderer/app/session/TeammateHeader.tsx", 2],
  ]),
  // The warning colour (V-P3, widened by Fable 2026-11-13): only for something Atlas tried that did
  // not go or was refused, each named. A state (paused, stopped, waiting, a count, a label, a hint)
  // is ink.
  warn: new Map([
    // A failed card's pill: "Didn't send" and every other failure (failure tone).
    ["renderer/components/card-state.tsx", 2],
    // A saved login Atlas could not use: its reason.
    ["renderer/app/cards/SavedLoginRow.tsx", 1],
    // A coding job's step that failed.
    ["renderer/app/cards/CodingJobView.tsx", 1],
    // "Couldn't stop": a coding job Atlas tried to stop.
    ["renderer/app/cards/CodingJobCard.tsx", 1],
    // A file whose checks failed (a make that did not go); "not checked" is ink.
    ["renderer/app/session/FileCards.tsx", 1],
    // A destructive option in a question: a caution directly before a yes that cannot be undone
    // (Fable 2026-11-13).
    ["renderer/app/cards/QuestionCard.tsx", 1],
    // An update that did not go: its bar.
    ["renderer/app/shell/Updates.tsx", 1],
    // Sign out of Atlas: the one key that ends this computer's sign-in, red as the developer
    // approved Account's redesign.
    ["renderer/app/settings/AccountTab.tsx", 1],
    // The rail's update card's bar while it downloads, as the too-old notice's.
    ["renderer/app/shell/UpdateCard.tsx", 1],
    // A caution directly before a yes that spends money or sends to many (Fable 2026-11-13; the
    // freeze holds): a spend over the credits left, people left out of a campaign, a card's
    // "before you say yes" caption.
    ["renderer/app/approvals/CostCard.tsx", 1],
    ["renderer/app/approvals/LaunchCard.tsx", 1],
    ["renderer/components/card-frame.tsx", 1],
    // Caution before connecting a consumer Claude subscription in a third-party app (Choose your
    // AI onboarding and Settings › Models): badge, inline note, and confirmation box.
    ["renderer/components/claude-risk.tsx", 7],
    // Caution before connecting Google: blocked training-by-default AI provider refusal and
    // consumer subscription training opt-out confirmation box.
    ["renderer/app/connectors/data-notice.tsx", 5],
    // A connection that stopped reading (the developer's design): its status words and
    // dot, and the edge of its card on Connectors, built-in and custom alike.
    ["renderer/app/connectors/connector-parts.tsx", 2],
    ["renderer/app/connectors/ConnectedList.tsx", 1],
    // A deal gone quiet on Sales' Deals: its `Gone quiet` pill, red in the developer's approved
    // Work design.
    ["renderer/app/work/board/DealsTable.tsx", 2],
    // An open item waiting on the user's move on Operations' Still open: its `You` pill, red in
    // the developer's approved Work design.
    ["renderer/app/work/board/OpenTable.tsx", 2],
    // A routine stuck on a run that did not go: its `Stuck` tag on Routines, red in the
    // developer's approved Routines design.
    ["renderer/app/routines/RoutineRows.tsx", 2],
    // Disconnect, the key that stops Atlas reading an app (red in the developer's design): the
    // `.btn-sever` rule alone, its words, edge, hover wash and focus ring.
    ["renderer/components/ui/paper.css", 6],
    // Destructive menu items (Delete chat, Delete routine): warning red text and soft red hover
    // highlight in the developer's approved design.
    ["renderer/components/ui/dropdown-menu.tsx", 3],
    // Emergency stop status pill, active ring, cap-breached meter bar, and validation error on
    // Settings' Safety & spend in the approved design.
    ["renderer/app/settings/SafetyTab.tsx", 5],
    // Global emergency-stop banner and failure banners across the app window.
    ["renderer/app/shell/Banners.tsx", 5],
    // Payment failed alert and unpaid invoice status on Settings › Billing.
    ["renderer/app/settings/BillingTab.tsx", 3],
    // Card save refusal message on Settings › Billing card sheet.
    ["renderer/app/settings/CardSheet.tsx", 1],
    // Payment failed status dot on Settings › Billing plan summary.
    ["renderer/app/settings/PlanSection.tsx", 1],
    // Interrupted chat reply card: subtle warning red icon badge on a failed turn.
    ["renderer/app/session/ReplyErrorCard.tsx", 2],
    // A send whose outcome is not known: app/approvals/card-outcome.ts gives "cant_tell" the
    // failure tone, so it is drawn through card-state.tsx above and counted there.
  ]),
};

/** Ice and ember written out. */
const BOOK_HEX = { grow: /#68c4ff/i, save: /#ff8a3d/i };

/** The files that draw money, the only ones that may use ice (Grow) or ember (Save). An unread
 * dot, a search hit, a focus ring or a live call is ink: colour in Atlas says money. */
const MONEY = new Set([
  "renderer/app/main-window.css",
  "renderer/app/approvals/CategoryTag.tsx",
  "renderer/app/approvals/FinanceCard.tsx",
  // The capsule's own copy of the tokens; its sheet draws the figures.
  "renderer/app/capsule/capsule-tokens.css",
  "renderer/app/capsule/sheet.css",
  "renderer/app/cards/ProductCard.tsx",
  "renderer/app/routines/CommerceSection.tsx",
  "renderer/app/session/CartModal.tsx",
  "renderer/components/book-mark.tsx",
  // The orb's light, the brand's own: it turns to a book's colour when it shows a figure.
  "renderer/components/orb/atlas-orb.js",
  // The pens a person draws on a picture with.
  "renderer/lib/image-markup.ts",
  "renderer/components/ui/paper.css",
]);
// A meaning class: text-work, bg-warn-soft, border-work/40, dotlight-working and the like, or the
// colour read through its variable in CSS, var(--color-warn).
const meaningUse = (token) =>
  new RegExp(
    `(?<![\\w-])(?:[a-z]+:)*(?:text|bg|border|ring|fill|stroke|outline|decoration|shadow|accent|caret|from|via|to|divide)-${token}(?:-soft|-line)?(?![\\w-])|dotlight-${token === "work" ? "working" : token}(?![\\w-])|var\\(--color-${token}(?:-soft|-line)?\\)`,
    "g",
  );
const MEANING_RE = {
  work: meaningUse("work"),
  warn: meaningUse("warn"),
  grow: new RegExp(meaningUse("grow").source),
  save: new RegExp(meaningUse("save").source),
};

// Blur belongs to what floats over the page: a dialog's scrim (default 2px, stronger 8px for
// full-app restart confirmation, plus reduce-transparency reset) and the picture viewer's.
const GLASS_AS_IS = new Map([
  ["renderer/components/ui/dialog.tsx", 3],
  ["renderer/app/files/PictureViewer.tsx", 1],
]);
const GLASS = /(?<![\w-])(?:[a-z]+:)*backdrop-(?:blur|filter|\[)|backdrop-filter\s*:/g;

const HEX = /#([0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![0-9a-zA-Z_-])/g;
const RGB = /rgba?\(\s*(\d{1,3})\s*[, ]\s*(\d{1,3})\s*[, ]\s*(\d{1,3})/g;
const PALETTE =
  /(?<![\w-])(?:[a-z]+:)*(?:text|bg|border|fill|stroke|ring|outline|from|to|via|decoration)-(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)-\d{2,3}(?![\w-])/g;
const EMDASH = /—/;
const EMOJI =
  /[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{1F000}-\u{1F2FF}\u{2B50}\u{2705}\u{274C}\u{2728}]/u;
const FAMILY = /font-family\s*:\s*([^;}]+)/g;
const FACES =
  /^(?:"?(?:Satoshi|Hanken Grotesk)"?|var\(--font(?:-[a-z]+)?\)|ui-monospace|SFMono-Regular|Menlo|Monaco|Consolas|"Liberation Mono"|"Courier New"|monospace|ui-sans-serif|system-ui|-apple-system|sans-serif|inherit)$/;

const hexOf = (text) => {
  let hex = text.toLowerCase();
  if (hex.length === 3) hex = [...hex].map((c) => c + c).join("");
  return hex.slice(0, 6);
};
const rgbHex = (r, g, b) => [r, g, b].map((n) => Number(n).toString(16).padStart(2, "0")).join("");

/** Green, teal, cyan and amber: hue 35 to 200 with some saturation (the brand retired them). */
function retired(hex) {
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  if (max - min < 0.18) return false;
  let hue;
  if (max === r) hue = ((g - b) / (max - min)) % 6;
  else if (max === g) hue = (b - r) / (max - min) + 2;
  else hue = (r - g) / (max - min) + 4;
  hue = (hue * 60 + 360) % 360;
  return hue >= 35 && hue <= 200;
}

/** The text with every comment blanked, block or line, trailing ones included, its line breaks kept
 * so line numbers hold. A `//` after a colon is a URL's, not a comment. */
const withoutComments = (text) =>
  text
    .replace(/\/\*[\s\S]*?\*\//g, (block) => block.replace(/[^\n]/g, " "))
    .replace(/(?<!:)\/\/.*$/gm, "");

function* walk(dir) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) yield* walk(path);
    // iCloud duplicates ("name 2.tsx") are not the app's files.
    else if (/\.(tsx?|css|js|mjs)$/.test(entry.name) && !/ \d\.\w+$/.test(entry.name)) yield path;
  }
}

const problems = [];
const fail = (rule, where, what) => problems.push(`${rule}\t${where}\t${what}`);

function checkSource() {
  const counts = {
    colour: new Map(),
    work: new Map(),
    warn: new Map(),
    glass: new Map(),
    words: new Map(),
  };
  const bump = (map, file, line) => {
    const was = map.get(file) ?? { n: 0, at: [] };
    was.n += 1;
    was.at.push(line);
    map.set(file, was);
  };
  for (const path of walk(src)) {
    // Named with `/` on any computer, as the allow lists name them.
    const file = relative(src, path).split(sep).join("/");
    const inRenderer = file.startsWith("renderer/");
    const lines = withoutComments(readFileSync(path, "utf8")).split("\n");
    lines.forEach((line, i) => {
      const at = `${file}:${i + 1}`;
      for (const m of line.matchAll(PALETTE))
        fail("retired", at, `Tailwind palette colour ${m[0]}`);
      if (line.includes("#") || line.includes("rgb")) {
        const colours = [
          ...(line.includes("#") ? [...line.matchAll(HEX)].map((m) => hexOf(m[1])) : []),
          ...(line.includes("rgb")
            ? [...line.matchAll(RGB)].map((m) => rgbHex(m[1], m[2], m[3]))
            : []),
        ];
        for (const hex of colours) {
          if (BANNED.has(hex) && !COLOUR_AS_IS.has(file))
            fail("retired", at, `#${hex} is a banned brand token`);
          if (retired(hex) && !COLOUR_AS_IS.has(file) && !RETIRED_AS_IS.has(file))
            fail("retired", at, `#${hex} is a retired hue`);
          if (inRenderer && !BRAND.has(hex)) bump(counts.colour, file, at);
        }
      }
      if (!inRenderer) return;
      for (const token of ["work", "warn"]) {
        if (!line.includes(token)) continue;
        for (let n = [...line.matchAll(MEANING_RE[token])].length; n > 0; n--)
          bump(counts[token], file, at);
      }
      if (!MONEY.has(file)) {
        for (const book of ["grow", "save"])
          if (MEANING_RE[book].test(line) || BOOK_HEX[book].test(line))
            fail("meaning", at, `${book} colour where no money is drawn: use ink`);
      }
      if (line.includes("backdrop-"))
        for (let n = [...line.matchAll(GLASS)].length; n > 0; n--) bump(counts.glass, file, at);
      if (/\.tsx?$/.test(file)) {
        if (EMDASH.test(line)) fail("words", at, "em dash");
        if (EMOJI.test(line)) bump(counts.words, file, at);
      }
      if (file.endsWith(".css"))
        for (const m of line.matchAll(FAMILY))
          for (const face of m[1].split(",").map((f) => f.trim()))
            if (face && !FACES.test(face)) fail("type", at, `font family ${face}`);
    });
  }
  const held = (rule, found, allowed) => {
    for (const [file, { n, at }] of found) {
      const most = allowed.get(file) ?? 0;
      if (n > most)
        fail(
          rule,
          at[most] ?? at[0],
          `${n} in ${file}, ${most} allowed (the allow lists are at the top of scripts/check-brand.mjs; a new use needs its reason there)`,
        );
    }
  };
  held("colour", counts.colour, COLOUR_AS_IS);
  held("meaning", counts.work, MEANING.work);
  held("meaning", counts.warn, MEANING.warn);
  held("glass", counts.glass, GLASS_AS_IS);
  held("words", counts.words, WORDS_AS_IS);
  checkRailHead();
  checkContrast();
}

/** WCAG contrast of two #rrggbb colours. */
function contrast(a, b) {
  const lum = (hex) => {
    const [r, g, bl] = [0, 2, 4].map((i) => {
      const c = parseInt(hex.slice(i, i + 2), 16) / 255;
      return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
  };
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

function extractBlock(css, pattern) {
  const match = pattern.exec(css);
  if (!match) return null;
  const start = match.index + match[0].length;
  let depth = 1;
  for (let i = start; i < css.length; i++) {
    if (css[i] === "{") depth++;
    else if (css[i] === "}") {
      depth--;
      if (depth === 0) return css.slice(start, i);
    }
  }
  return null;
}

function parseColorTokens(block) {
  const map = new Map();
  for (const m of block.matchAll(/(--[a-z0-9-]+):\s*([^;]+);/gi)) {
    const val = m[2].trim();
    const hexMatch = /^#([0-9a-fA-F]{3,6})\b/.exec(val);
    if (hexMatch) map.set(m[1], hexOf(hexMatch[1]));
    else {
      const refMatch = /^var\((--[a-z0-9-]+)\)$/.exec(val);
      map.set(m[1], refMatch ? refMatch[1] : null);
    }
  }
  return map;
}

/** Faintest text (`ink-3`) and chat bubble text hold 4.5:1 across Light, Dark, and Obsidian. */
function checkContrast() {
  const css = withoutComments(readFileSync(join(renderer, "app/main-window.css"), "utf8"));
  const lightBlock = extractBlock(css, /@theme\s*\{/);
  const darkBlock = extractBlock(css, /:root\[data-theme="dark"\]\s*\{/);
  const obsidianBlock = extractBlock(
    css,
    /:root\[data-theme="dark"\]\[data-theme-variant="obsidian"\]\s*\{/,
  );
  const baseFills = [
    "--color-paper",
    "--color-paper-2",
    "--color-paper-3",
    "--color-well",
    "--color-bubble-atlas",
  ];
  const darkFills = [...baseFills, "--surface-elevated"];
  const themes = [
    ["light", lightBlock, null, baseFills],
    ["dark", darkBlock, "light", darkFills],
    ["obsidian", obsidianBlock, "dark", darkFills],
  ];
  const maps = new Map();
  for (const [name, block, parent, fills] of themes) {
    if (!block) {
      fail("contrast", "renderer/app/main-window.css", `missing ${name} token block`);
      continue;
    }
    const merged = new Map(parent ? maps.get(parent) : undefined);
    for (const [k, v] of parseColorTokens(block)) merged.set(k, v);
    maps.set(name, merged);
    const resolveHex = (key, depth = 0) => {
      if (depth > 4) return null;
      const v = merged.get(key);
      if (!v) return null;
      return v.startsWith("--") ? resolveHex(v, depth + 1) : v;
    };
    const assertPair = (fgKey, bgKey) => {
      const fg = resolveHex(fgKey);
      const bg = resolveHex(bgKey);
      const fgLabel = fgKey.replace(/^--color-/, "");
      const bgLabel = bgKey.replace(/^--(?:color-)?/, "");
      if (!fg || !bg) {
        fail(
          "contrast",
          "renderer/app/main-window.css",
          `${name} missing ${fgLabel} or ${bgLabel}`,
        );
        return;
      }
      const ratio = contrast(fg, bg);
      if (!(ratio >= 4.5))
        fail(
          "contrast",
          "renderer/app/main-window.css",
          `${name} ${fgLabel} #${fg} on ${bgLabel} #${bg} is ${ratio.toFixed(2)}:1, under 4.5`,
        );
    };
    for (const fill of fills) assertPair("--color-ink-3", fill);
    assertPair("--color-bubble-user-ink", "--color-bubble-user");
    assertPair("--color-ink", "--color-bubble-atlas");
  }
}

/** The rail's head draws the lockup or the mark; "Atlas" is never set there as text. */
function checkRailHead() {
  const path = join(renderer, "app/shell/Rail.tsx");
  if (!existsSync(path)) return;
  const text = readFileSync(path, "utf8");
  const start = text.indexOf("function RailHead");
  const next = text.indexOf("\nfunction ", start + 1);
  const head = text.slice(start, next === -1 ? undefined : next);
  if (!/<Lockup\b/.test(head) || !/<AtlasMark\b/.test(head))
    fail(
      "rail",
      "renderer/app/shell/Rail.tsx",
      "the rail's head does not draw the lockup and mark",
    );
  if (/>\s*Atlas\b[^<]*</.test(head))
    fail("rail", "renderer/app/shell/Rail.tsx", 'the rail\'s head sets "Atlas" as text');
}

const sha = (path) => createHash("sha256").update(readFileSync(path)).digest("hex");

/** Each brand image the app ships is the kit's file, byte for byte. */
function checkFiles() {
  const manifest = JSON.parse(readFileSync(join(desktop, "scripts", "brand-kit.json"), "utf8"));
  const kit = flag("--kit");
  for (const [shipped, { kit: from, sha256 }] of Object.entries(manifest.files)) {
    const path = join(desktop, shipped);
    if (!existsSync(path)) {
      fail("files", shipped, "missing");
      continue;
    }
    if (sha(path) !== sha256) fail("files", shipped, `is not the kit's ${from}`);
    if (kit) {
      const source = join(kit, from);
      if (!existsSync(source)) fail("files", from, "not in the kit");
      else if (sha(source) !== sha256) fail("files", from, "the kit's file changed: sync it");
    }
  }
  for (const [shipped, { made, sha256 }] of Object.entries(manifest.own ?? {})) {
    const path = join(desktop, shipped);
    if (!existsSync(path)) fail("files", shipped, "missing");
    else if (sha(path) !== sha256) fail("files", shipped, `is not what ${made} draws: run it`);
  }
  // Every image in the brand folder is listed, so nothing drawn by hand gets in.
  const brand = join(renderer, "assets/brand");
  for (const name of readdirSync(brand)) {
    // Hidden files (Finder's .DS_Store) are not shipped images.
    if (name.startsWith(".")) continue;
    const shipped = posix.join("src", relative(src, join(brand, name)).split(sep).join("/"));
    const listed = manifest.files[shipped] || manifest.own?.[shipped];
    if (statSync(join(brand, name)).isFile() && !listed && !/ \d\./.test(name))
      fail("files", shipped, "not from the kit (add it to scripts/brand-kit.json from the kit)");
  }
}

// ---- Live: the built pages, as the user sees them ----

/** The app's colour tokens from main-window.css and teammate-colors.css, as #rrggbb. */
function tokenColours() {
  const css = readFileSync(join(renderer, "app/main-window.css"), "utf8");
  const found = new Set(BRAND);
  for (const m of css.matchAll(/--color-[a-z0-9-]+:\s*#([0-9a-fA-F]{3,8})\b/g))
    found.add(hexOf(m[1]));
  const teammateCss = join(renderer, "app/teammates/teammate-colors.css");
  if (existsSync(teammateCss)) {
    for (const m of readFileSync(teammateCss, "utf8").matchAll(/#([0-9a-fA-F]{3,6})\b/g))
      found.add(hexOf(m[1]));
  }
  return found;
}

async function checkLive(urls) {
  const { createRequire } = await import("node:module");
  const { chromium } = createRequire(join(desktop, "package.json"))("playwright-core");
  const tokens = [...tokenColours()];
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  try {
    for (const url of urls)
      for (const [width, height] of [
        [1280, 800],
        [840, 560],
      ]) {
        const page = await browser.newPage({ viewport: { width, height } });
        await page.goto(url, { waitUntil: "load", timeout: 120000 });
        await page.waitForTimeout(1500);
        const check = async (where) => {
          const found = [
            ...(await page.evaluate(liveRules, tokens)),
            ...(await page.evaluate(brandProportions)),
          ];
          for (const [rule, what] of found) fail(rule, `${where} ${width}x${height}`, what);
        };
        await check(url);
        // --walk: every page the rail opens, in the same window.
        if (args.includes("--walk")) await walkRail(page, url, check);
        await page.close();
      }
  } finally {
    await browser.close();
  }
}

async function walkRail(page, url, check) {
  const rows = page.locator(
    'nav[aria-label="Atlas"] [role="group"] button[aria-label], nav[aria-label="Atlas"] [data-rail-foot] button[aria-label]',
  );
  const names = await rows.evaluateAll((all) => all.map((b) => b.getAttribute("aria-label")));
  for (const label of names) {
    const row = page.locator(`nav[aria-label="Atlas"] button[aria-label="${label}"]`).first();
    if (!(await row.isVisible().catch(() => false))) {
      const expand = page.getByRole("button", { name: /Expand sidebar|Menu/ }).first();
      if (await expand.isVisible().catch(() => false)) await expand.click();
    }
    await row.click({ timeout: 5000 }).catch(() => fail("walk", url, `could not open ${label}`));
    await page.waitForTimeout(1200);
    await check(`${url} > ${label}`);
  }
}

/** Runs in the page: every brand image ([data-brand], the mark and the lockup) is drawn in
 * its own file's proportions. Each one's SVG is read for its viewBox; a drawn width-to-height more
 * than 1% off the file's fails, in either direction. */
async function brandProportions() {
  const out = [];
  for (const img of document.querySelectorAll("img[data-brand]")) {
    const box = img.getBoundingClientRect();
    if (box.width === 0 || box.height === 0) continue;
    const text = await fetch(img.currentSrc || img.src).then(
      (r) => r.text(),
      () => "",
    );
    // A small SVG may be inlined as a data URL, its quotes turned single (Vite's inliner).
    const view = /viewBox=["']\s*[-\d.]+[\s,]+[-\d.]+[\s,]+([\d.]+)[\s,]+([\d.]+)/.exec(text);
    if (!view) {
      out.push(["proportion", `cannot read the viewBox of the ${img.dataset.brand}`]);
      continue;
    }
    const file = Number(view[1]) / Number(view[2]);
    const drawn = box.width / box.height;
    const off = Math.abs(drawn / file - 1);
    if (off > 0.01)
      out.push([
        "proportion",
        `the ${img.dataset.brand} is drawn ${box.width.toFixed(1)} x ${box.height.toFixed(1)}, ${(off * 100).toFixed(1)}% off its file's ${view[1]} x ${view[2]}`,
      ]);
  }
  return out;
}

/** Runs in the page. Returns [rule, what] for each departure. */
function liveRules(tokens) {
  const out = [];
  const seen = new Set();
  const say = (rule, what) => {
    const key = `${rule} ${what}`;
    if (!seen.has(key)) out.push([rule, what]);
    seen.add(key);
  };
  const hex = (css) => {
    const m = /rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?/.exec(css);
    if (!m || m[4] === "0") return null;
    return [m[1], m[2], m[3]].map((n) => Number(n).toString(16).padStart(2, "0")).join("");
  };
  // A colour drawn at some alpha over paper is still its token: compare the base colour.
  const known = new Set(tokens);
  const name = (el) =>
    `${el.tagName.toLowerCase()}${el.id ? `#${el.id}` : ""} "${(el.textContent ?? "").trim().slice(0, 40)}"`;
  const PLUM = "5b2a63";
  const MONEY = new Set(["68c4ff", "ff8a3d"]);
  for (const el of document.body.querySelectorAll("*")) {
    const style = getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden") continue;
    // A connected app's view paints itself inside its own frame: not Atlas's to brand (Fable
    // 2026-11-13). What Atlas hands it is view-theme.ts, checked by its own test.
    if (el.closest("[data-view]")) continue;
    const own = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
    if (own) {
      const face = style.fontFamily.split(",")[0].replace(/["']/g, "").trim();
      if (face !== "Hanken Grotesk" && face !== "Satoshi" && !el.closest("code, pre, [data-code]"))
        say("type", `${face} on ${name(el)}`);
      const text = [...el.childNodes]
        .filter((n) => n.nodeType === 3)
        .map((n) => n.textContent)
        .join("");
      if (/—/.test(text)) say("words", `em dash in ${name(el)}`);
      if (/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/u.test(text))
        say("words", `emoji in ${name(el)}`);
      const colour = hex(style.color);
      if (colour && !known.has(colour)) say("colour", `#${colour} text on ${name(el)}`);
      if (colour === PLUM && !el.closest("[data-working], .dotlight-working"))
        say("meaning", `plum text at rest on ${name(el)}`);
      if (colour && MONEY.has(colour)) {
        if (/[$€£]\s?\d/.test(text))
          say("meaning", `a coloured dollar figure on ${name(el)} (Hard Dollar Ink Rule)`);
        else if (!el.closest("[data-book], [data-money]"))
          say("meaning", `a money colour on ${name(el)}, which is not money`);
      }
    }
    const fill = hex(style.backgroundColor);
    if (fill && !known.has(fill)) say("colour", `#${fill} fill on ${name(el)}`);
    if (fill === PLUM && !el.closest("[data-working], .dotlight-working"))
      say("meaning", `plum fill at rest on ${name(el)}`);
    if (style.backdropFilter && style.backdropFilter !== "none" && el.closest("main"))
      say("glass", `backdrop-filter inside main on ${name(el)}`);
    // Each layer is "colour x y blur spread"; a ring (blur 0) is an edge, not a glow.
    for (const layer of (style.boxShadow ?? "none").split(/,(?![^(]*\))/)) {
      const colour = /rgba?\([^)]*\)/.exec(layer);
      const lengths = [...layer.replace(colour?.[0] ?? "", "").matchAll(/(-?[\d.]+)px/g)];
      const blur = Number(lengths[2]?.[1] ?? 0);
      const c = colour && hex(colour[0]);
      if (blur > 0 && c && !["000000", "121117", "09090d", "ffffff"].includes(c))
        say("glass", `a coloured blurred shadow #${c} on ${name(el)}`);
    }
  }
  const rail = document.querySelector('nav[aria-label="Atlas"]');
  const head = rail?.querySelector("[data-rail-brand]");
  if (head && /\bAtlas\b/.test(head.textContent ?? ""))
    say("rail", 'the rail\'s head sets "Atlas" as text');
  return out;
}

const live = args.includes("--live")
  ? args.slice(args.indexOf("--live") + 1).filter((a) => !a.startsWith("--"))
  : null;
if (live) await checkLive(live);
else {
  checkSource();
  checkFiles();
}
if (problems.length) {
  console.error(problems.join("\n"));
  console.error(
    `check-brand: ${problems.length} departure${problems.length === 1 ? "" : "s"} from the brand`,
  );
  process.exit(1);
}
console.log(
  `check-brand: ${live ? `${live.length} page(s) at two sizes` : "source and shipped files"} on brand`,
);
