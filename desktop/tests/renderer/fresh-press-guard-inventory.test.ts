// Where the fresh-press guard (fresh-press-guard.ts) must be, and what could get past it. The
// guard is on the window, so a raw <button>, <a>, <form> or a field reading "Enter" is covered
// wherever it is drawn. What can still escape it is a page or frame without the guard, a key
// listener that hears keys before it, and a press the browser makes without a keydown.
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
    // renderer/main.tsx draws App, which draws the pill (#capsule) or the main window.
    expect(textOf("renderer/app/MainWindow.tsx")).toMatch(/guardKeys\(window\)/);
    expect(textOf("renderer/app/capsule/Capsule.tsx")).toMatch(/guardKeys\(window\)/);
    expect(textOf("canvas/runtime.tsx")).toMatch(/guardKeys\(window\)/);
  });

  it("every window main opens loads a guarded page or is named here with why it needs none", () => {
    expect(named(/new BrowserWindow\(/)).toEqual([
      "main/canvas-pdf.ts", // offscreen, printed to PDF, never shown or keyed
      "main/capsule.ts", // renderer/index.html#capsule: guarded
      "main/compose/ring-window.ts", // a data: page with no keys
      "main/startup-window.ts", // the could-not-start page: Copy details and Quit links, no act
      "main/windows.ts", // renderer/index.html: guarded
    ]);
  });

  it("every frame is named: keys inside a frame never reach the window around it", () => {
    expect(named(/<iframe\b|createElement\("iframe"\)/)).toEqual([
      "renderer/app/approvals/email-thread.tsx", // an email's HTML, sandboxed with no scripts
      "renderer/app/files/SealedPage.tsx", // a Canvas: canvas/runtime.tsx mounts with the guard
      "renderer/app/files/kept-canvas-frames.tsx", // the same Canvas frames, drawn ahead
      // An app's own page (MCP Apps), made by the chat's keeper (FIX-SPEC-R6 S28): its keys are
      // the view's; main keeps a second Escape and hands on Cmd+K only (main/view-keys.ts).
      "renderer/app/views/view-keeper.ts",
    ]);
  });

  it("nothing hears a key before the guard or presses on a key the guard never sees", () => {
    // Other window capture listeners run beside the guard whatever their order (stopPropagation on
    // the window stops the event going down, not the window's other listeners), so each is named
    // with what it reads; none acts on Return or Space. Only stopImmediatePropagation could keep
    // the guard from hearing a key, and only the take-over's node listener calls it (after the
    // window's capture, inside [data-keys-pass]). keypress would be a second press path.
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
      "renderer/app/session/Composer.tsx", // Escape stops Atlas
      "renderer/app/settings/KeyPicker.tsx", // records a new hotkey
      "renderer/app/shell/Updates.tsx", // holds the window's keys; lets Return and Space through
      "renderer/components/fresh-press-guard.ts", // the guard
      "renderer/lib/keyboard-focus.ts", // marks keyboard use for focus rings
    ]);
    // The guard itself stops a refused repeat outright (F6); the take-over's node listener is the
    // only other caller, inside the pass-through.
    expect(named(/stopImmediatePropagation/)).toEqual([
      "renderer/app/screen/mac-keys.ts",
      "renderer/components/fresh-press-guard.ts",
    ]);
    expect(named(/keypress|onKeyPress/)).toEqual([]);
  });

  it("only the Screen's view lets held keys through, on every platform", () => {
    expect(named(/keysPass|data-keys-pass/)).toEqual([
      "renderer/app/screen/screen-view.ts",
      "renderer/components/fresh-press-guard.ts",
    ]);
  });

  it("every multi-line field that acts on a plain Return is marked, or named with why not", () => {
    // A held Return types new lines in a text area or a document unless it is marked
    // `data-acts-on-return`: a field that sends or acts on Return must carry the mark. A key
    // handler imported from another file counts as the field's own (merge B1, the verifier's
    // first blind spot).
    expect(
      multiLineReturnFields(FILES),
      "a multi-line field that acts on a plain Return: mark it `data-acts-on-return` and list it " +
        "here as (marked), or list it unmarked with why a held Return can't act",
    ).toEqual([
      "renderer/app/approvals/BrowserCard.tsx", // Enter read on a one-line <input> only
      "renderer/app/approvals/in-place.tsx (marked)", // the draft's words open the editor on Return
      "renderer/app/meeting/WriteUpTab.tsx (marked)", // its box sends on Return
      "renderer/app/memory/FileSections.tsx", // ⌘Return only, refused held everywhere
      "renderer/components/ui/prompt-field.tsx (marked)", // sends its form on Return
    ]);
  });

  it("no element that is not a control acts on a plain Return unless it is marked", () => {
    // The guard knows a button, a link, a field and an element with a control's role. Anything else
    // that takes focus (a tabIndex, a role) and acts on Return itself, directly or through a
    // handler defined elsewhere, must carry `data-acts-on-return`, or a held Return acts on every
    // repeat (merge B1, the verifier's second blind spot: the Connectors tile pressed Connect).
    expect(
      unmarkedReturnElements(FILES),
      "these take focus and act on a plain Return but aren't marked: add `data-acts-on-return` " +
        "to the element (components/fresh-press-guard.ts), or draw it as a Button",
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
      text: 'export const M = () => <div tabIndex={0} data-acts-on-return="" onKeyDown={(e) => e.key === "Enter" && act()}>x</div>;\n',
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
