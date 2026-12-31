// Where the fresh-press guard must be, and what could still get past it.
import { readdirSync, readFileSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { describe, expect, it } from "vitest";
import { multiLineReturnFields, type Source, unmarkedReturnElements } from "./return-reach";

const ROOT = join(import.meta.dirname, "../../src");

function sources(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return sources(path);
    return /\.tsx?$/.test(entry.name) && !/\.test\.tsx?$/.test(entry.name) ? [path] : [];
  });
}
const code = (text: string) =>
  text.replace(/\/\*[\s\S]*?\*\//g, (c) => c.replace(/[^\n]/g, " ")).replace(/\/\/.*$/gm, "");
const FILES = sources(ROOT).map((path) => ({
  name: relative(ROOT, path).split(sep).join("/"),
  text: code(readFileSync(path, "utf8")),
}));
const named = (pattern: RegExp) =>
  FILES.filter(({ text }) => pattern.test(text))
    .map(({ name }) => name)
    .sort();
const textOf = (name: string) => FILES.find((file) => file.name === name)?.text ?? "";

describe("one fresh-press guard per page", () => {
  it("every React root is a page that puts the guard on its window", () => {
    expect(named(/\bcreateRoot\(/)).toEqual(["canvas/runtime.tsx", "renderer/main.tsx"]);
    expect(textOf("renderer/app/MainWindow.tsx")).toMatch(/useGuardKeys\(\)/);
    expect(textOf("renderer/components/fresh-press-guard.ts")).toMatch(/guardKeys\(window\)/);
    expect(textOf("renderer/app/capsule/Capsule.tsx")).toMatch(/guardKeys\(window\)/);
    expect(textOf("canvas/runtime.tsx")).toMatch(/guardKeys\(window\)/);
  });

  it("every window main opens loads a guarded page or is named here with why it needs none", () => {
    expect(named(/new BrowserWindow\(/)).toEqual([
      "main/canvas-pdf.ts", // offscreen, printed to PDF, never shown or keyed
      "main/canvas-render.ts", // offscreen, captured to PNG, never shown or keyed
      "main/capsule.ts", // renderer/index.html#capsule: guarded
      "main/compose/point-picker.ts", // crosshair overlay data: page; only Escape cancels via before-input-event
      "main/compose/ring-window.ts", // a data: page with no keys
      "main/permission-coach/coach-window.ts", // renderer/index.html#permission-coach: focusable: false drag coach, takes no keyboard focus
      "main/picture-render.ts", // offscreen, captured to a picture, never shown or keyed
      "main/screen-control/border.ts", // click-through active-border data: page with no keys
      "main/startup-window.ts", // the could-not-start page: Copy details and Quit links, no act
      "main/windows.ts", // renderer/index.html: guarded
    ]);
  });

  it("every frame is named: keys inside a frame never reach the window around it", () => {
    expect(named(/<iframe\b|createElement\("iframe"\)/)).toEqual([
      "renderer/app/approvals/email-thread.tsx", // an email's HTML, sandboxed with no scripts
      "renderer/app/files/SealedPage.tsx", // a Canvas: canvas/runtime.tsx mounts with the guard
      "renderer/app/files/kept-canvas-frames.tsx", // the same Canvas frames, drawn ahead
      "renderer/app/session/CodeBrowserTab.tsx", // local dev-server preview, sandboxed
      // An app's own page (MCP Apps): its keys are the view's; main keeps a second Escape and Cmd+K
      // only.
      "renderer/app/views/view-keeper.ts",
    ]);
  });

  it("nothing hears a key before the guard or presses on a key the guard never sees", () => {
    // Every window capture listener hears a key, whatever the order; only stopImmediatePropagation
    // hides one.
    expect(
      FILES.flatMap(({ name, text }) =>
        /\b(window|document|win)\.addEventListener\(\s*["']key(down|up)["'][^;]*?(\btrue\b|capture)/.test(
          text,
        )
          ? [name]
          : [],
      ).sort(),
    ).toEqual([
      "renderer/app/files/PictureViewer.tsx", // Escape, arrows, zoom keys
      "renderer/app/home/HomeClock.tsx", // Escape, only while the hour is pulled
      "renderer/app/needs/tray-motion.ts", // arrows on the tray; Escape puts back what is held
      "renderer/app/session/Composer.tsx", // Escape stops Atlas
      "renderer/app/settings/KeyPicker.tsx", // records a new hotkey
      "renderer/app/shell/Updates.tsx", // holds the window's keys; lets Return and Space through
      "renderer/components/fresh-press-guard.ts", // the guard
      "renderer/components/orb/orb-hand.ts", // Escape, only while the orb is held
      "renderer/components/orb/use-reach.ts", // a letter typed at rest: never Return or Space
      // Escape while an answer waits to go; in an empty message box, an answer's letter and the
      // Return that sends it, which the guard, listening first, lets through only when fresh.
      "renderer/components/use-question-keys.ts",
      "renderer/lib/keyboard-focus.ts", // marks keyboard use for focus rings
      "renderer/lib/use-card-hand.ts", // Escape, only while a board's card is held
      "renderer/lib/use-carry.ts", // Escape, only while a reminder is carried
      "renderer/lib/use-custom-shortcut.ts", // records a new Code shortcut
      "renderer/lib/use-put-back.ts", // Escape alone, while something is in the hand
    ]);
    expect(named(/stopImmediatePropagation/)).toEqual([
      "renderer/app/screen/mac-keys.ts",
      "renderer/components/fresh-press-guard.ts",
      "renderer/components/use-question-keys.ts", // those same keys, heard after the guard
      "renderer/lib/until-let-go.ts", // Escape alone, while the pointer holds something
    ]);
    expect(named(/keypress|onKeyPress/)).toEqual([]);
  });

  it("only the Screen's views let held keys through, on every platform", () => {
    expect(named(/keysPass|data-keys-pass/)).toEqual([
      "renderer/app/screen/page-view.ts",
      "renderer/app/screen/screen-view.ts",
      "renderer/components/fresh-press-guard.ts",
    ]);
  });

  it("every multi-line field that acts on a plain Return is marked, or named with why not", () => {
    expect(
      multiLineReturnFields(FILES),
      "a multi-line field that acts on a plain Return: spread `actsOnReturn` on it and list it " +
        "here as (marked), or list it unmarked with why a held Return can't act",
    ).toEqual([
      "renderer/app/approvals/edit-line.tsx", // a title's Return only keeps a line break out of it
      "renderer/app/approvals/in-place.tsx (marked)", // the draft's words open the editor on Return
      "renderer/app/files/ReviewCommentsTray.tsx", // ⌘Return only, refused held everywhere
      "renderer/app/meeting/WriteUpTab.tsx (marked)", // its box sends on Return
      "renderer/app/memory/FileSections.tsx", // ⌘Return only, refused held everywhere
      "renderer/app/memory/MemoryEditors.tsx (marked)", // a line's words are saved on Return
      "renderer/app/plugins/SkillFolderModal.tsx", // textarea never submits on Return; only the new-file input acts on Enter
      "renderer/app/session/CodeDiffViewer.tsx", // ⌘Return only, refused held everywhere
      // PromptField carries actsOnReturn; picks active @ mention on Enter
      "renderer/app/session/Composer.tsx",
      "renderer/components/ui/prompt-field.tsx (marked)", // sends its form on Return
    ]);
  });

  it("no element that is not a control acts on a plain Return unless it is marked", () => {
    expect(
      unmarkedReturnElements(FILES),
      "these take focus and act on a plain Return but aren't marked: spread `actsOnReturn` on " +
        "the element (components/fresh-press-guard.ts), or draw it as a Button",
    ).toEqual([]);
  });

  it("the two Return checks see what they are for (planted)", () => {
    const helper: Source = {
      name: "renderer/lib/keys.ts",
      text: 'export const sendOnReturn = (go: () => void) => (e: { key: string }) => { if (e.key === "Enter") go(); };\n',
    };
    const field: Source = {
      name: "renderer/app/x/Field.tsx",
      text: 'import { sendOnReturn } from "../../lib/keys";\nexport const F = () => <textarea onKeyDown={sendOnReturn(go)} />;\n',
    };
    const tile: Source = {
      name: "renderer/app/x/Tile.tsx",
      text: 'const press = (e: { key: string }) => { if (e.key === "Enter") act(); };\nexport const T = () => <div tabIndex={0} onKeyDown={press}>x</div>;\n',
    };
    const marked: Source = {
      name: "renderer/app/x/Marked.tsx",
      text: 'export const M = () => <div tabIndex={0} {...actsOnReturn} onKeyDown={(e) => e.key === "Enter" && act()}>x</div>;\n',
    };
    const imported: Source = {
      name: "renderer/app/x/Row.tsx",
      text: 'import { sendOnReturn } from "../../lib/keys";\nexport const R = () => <li role="row" tabIndex={-1} onKeyDown={sendOnReturn(go)} />;\n',
    };
    expect(multiLineReturnFields([helper, field])).toEqual(["renderer/app/x/Field.tsx"]);
    expect(unmarkedReturnElements([helper, tile, marked, imported])).toEqual([
      "renderer/app/x/Tile.tsx:2 <div>",
      "renderer/app/x/Row.tsx:2 <li>",
    ]);
  });
});
