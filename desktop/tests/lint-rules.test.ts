// The renderer's shape rules, as `bun lint` reads them from .oxlintrc.json (lint/config.mjs): each
// refuses the mistake and names what to write instead.
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { isRecord } from "../src/shared/narrow";
import { lintProbe } from "./lint-probe";

/** The shape rules: the config's own plugins, and the built-in restricted ones it sets. */
const OURS =
  /^((set-aside|effect-reads|page-effects|memos|ui-looks|edges|locales|hidden-consoles|tests|query-reads|react-you-might-not-need-an-effect)\/|no-restricted-(globals|properties|imports|syntax)$)/;

/** What the shape rules say of `code` were it the renderer's file at `path`. */
function said(path: string, code: string): string[] {
  return lintProbe(path, code)
    .filter((finding) => OURS.test(finding.rule))
    .map((finding) => `${finding.rule}: ${finding.text}`);
}

describe("timers in the renderer", () => {
  it("refuse a raw timer, naming the helper's own", async () => {
    const words = await said(
      "src/renderer/app/home/Probe.tsx",
      "export const wait = () => setTimeout(() => undefined, 10);\n" +
        "export const frame = () => window.requestAnimationFrame(() => undefined);\n",
    );
    expect(words).toEqual([
      expect.stringMatching(/^no-restricted-globals: .*`after\(ms, run\)`.*lib\/timers\.ts/),
      expect.stringMatching(/^no-restricted-properties: .*`nextFrame\(run\)`.*lib\/timers\.ts/),
    ]);
  });

  it("let the helper itself set them", async () => {
    expect(
      await said("src/renderer/lib/timers.ts", "export const t = () => setTimeout(() => 0, 1);\n"),
    ).toEqual([]);
  });
});

describe("set-aside toasts in the renderer", () => {
  it("refuse one without its Undo, naming toastSetAside", async () => {
    const words = await said(
      "src/renderer/app/cards/Probe.ts",
      'import { toast } from "../../components/toast";\n' +
        'import { setAsideWords } from "../../../shared/card-outcome";\n' +
        "export const say = (until: number, zone?: string) =>\n" +
        "  toast(setAsideWords(until, Date.now(), zone));\n",
    );
    expect(words).toEqual([
      expect.stringMatching(/^set-aside\/no-restricted-syntax: .*toastSetAside/),
    ]);
  });

  it("let the set-aside toast itself show the words", async () => {
    const code = readFileSync(
      new URL("../src/renderer/app/cards/set-aside-toast.ts", import.meta.url),
      "utf8",
    );
    expect(await said("src/renderer/app/cards/set-aside-toast.ts", code)).toEqual([]);
  });
});

describe("imports between page folders", () => {
  it("refuse one page reaching into another's files, naming its index", async () => {
    const words = await said(
      "src/renderer/app/meeting/Probe.tsx",
      'import { meetingName } from "../calendar/calendar-words";\nexport const n = meetingName;\n',
    );
    expect(words).toEqual([
      expect.stringContaining("import from src/renderer/app/calendar/index.ts"),
    ]);
  });

  it("let a page import another through its index, and its own files freely", async () => {
    expect(
      await said(
        "src/renderer/app/meeting/Probe.tsx",
        'import { meetingName } from "../calendar";\nimport { RecordingKeys } from "./RecordingKeys";\n' +
          "export const n = [meetingName, RecordingKeys];\n",
      ),
    ).toEqual([]);
  });
});

describe("effects in the renderer", () => {
  it("refuse an effect that copies a read's answer into state, naming useQuery", async () => {
    const words = await said(
      "src/renderer/api/Probe.tsx",
      'import { useEffect, useState } from "react";\n' +
        "export function useProbe() {\n" +
        "  const [id, setId] = useState<string | null>(null);\n" +
        "  useEffect(() => {\n" +
        "    void window.atlas.thisDevice().then((found) => setId(found));\n" +
        "  }, []);\n" +
        "  return id;\n" +
        "}\n",
    );
    expect(words).toEqual([expect.stringMatching(/^effect-reads\/.*read it with useQuery/)]);
  });

  // Each of the plugin's rules that is on, refusing its own mistake (the plugin's README).
  const effects: [rule: string, body: string][] = [
    [
      "no-derived-state",
      "export function Probe({ first, last }: { first: string; last: string }) {\n" +
        '  const [full, setFull] = useState("");\n' +
        "  useEffect(() => {\n" +
        "    setFull(first + ' ' + last);\n" +
        "  }, [first, last]);\n" +
        "  return full;\n" +
        "}\n",
    ],
    [
      "no-chain-state-updates",
      "export function Probe() {\n" +
        "  const [round, setRound] = useState(1);\n" +
        "  const [over, setOver] = useState(false);\n" +
        "  useEffect(() => {\n" +
        "    if (round > 10) setOver(true);\n" +
        "  }, [round]);\n" +
        "  return [over, setRound];\n" +
        "}\n",
    ],
    [
      "no-adjust-state-on-prop-change",
      "export function Probe({ items }: { items: string[] }) {\n" +
        "  const [reversed, setReversed] = useState(false);\n" +
        "  const [picked, setPicked] = useState<string | null>(null);\n" +
        "  useEffect(() => {\n" +
        "    setPicked(null);\n" +
        "  }, [items]);\n" +
        "  return [reversed, setReversed, picked, setPicked];\n" +
        "}\n",
    ],
    [
      "no-reset-all-state-on-prop-change",
      "export function Probe({ items }: { items: string[] }) {\n" +
        "  const [picked, setPicked] = useState<string | null>(null);\n" +
        "  useEffect(() => {\n" +
        "    setPicked(null);\n" +
        "  }, [items]);\n" +
        // The plugin counts reads of the state as more state, so the probe reads none.
        "}\n",
    ],
    [
      "no-external-store-subscription",
      "export function useProbe() {\n" +
        "  const [online, setOnline] = useState(true);\n" +
        "  useEffect(() => {\n" +
        "    function update() {\n" +
        "      setOnline(navigator.onLine);\n" +
        "    }\n" +
        "    update();\n" +
        '    window.addEventListener("online", update);\n' +
        '    return () => window.removeEventListener("online", update);\n' +
        "  }, []);\n" +
        "  return online;\n" +
        "}\n",
    ],
    [
      "no-initialize-state",
      "export function Probe() {\n" +
        "  const [words, setWords] = useState<string>();\n" +
        "  useEffect(() => {\n" +
        '    setWords("Hello");\n' +
        "  }, []);\n" +
        "  return words;\n" +
        "}\n",
    ],
  ];

  it.each(effects)("refuse what %s names", async (rule, body) => {
    const words = await said(
      "src/renderer/app/home/Probe.tsx",
      `import { useEffect, useState } from "react";\n${body}`,
    );
    expect(words).toContainEqual(
      expect.stringMatching(new RegExp(`^react-you-might-not-need-an-effect/${rule}: `)),
    );
  });
});

describe("effects in page code", () => {
  const ALLOWED: unknown = JSON.parse(
    readFileSync(new URL("../page-effects.json", import.meta.url), "utf8"),
  );
  const listed =
    isRecord(ALLOWED) && isRecord(ALLOWED.files)
      ? Object.entries(ALLOWED.files).flatMap(([path, count]) =>
          typeof count === "number" ? [[path, count] as const] : [],
        )
      : [];
  /** A component holding `count` effects, each one the plugins above have no quarrel with. */
  const holding = (count: number) =>
    'import { useEffect } from "react";\nexport function Probe() {\n' +
    "  useEffect(() => window.atlas.dock.setBadge(1), []);\n".repeat(count) +
    "  return null;\n}\n";
  const NEW_EFFECT =
    /^page-effects\/no-new-effect: A page holds no new effect.*useQuery.*lib\/timers\.ts.*shared hook.*src\/renderer\/lib\//;

  it("refuse a new effect in a page, naming what to use instead", async () => {
    expect(await said("src/renderer/app/home/Probe.tsx", holding(1))).toEqual([
      expect.stringMatching(NEW_EFFECT),
    ]);
  });

  it.each(["lib", "store", "api", "components"])(
    "let a shared hook in %s hold one",
    async (dir) => {
      expect(await said(`src/renderer/${dir}/Probe.tsx`, holding(2))).toEqual([]);
    },
  );

  it("count an effect however it is reached", async () => {
    const words = await said(
      "src/renderer/app/home/Probe.tsx",
      'import * as React from "react";\nimport Default, { default as Named } from "react";\n' +
        'import { useEffect, useLayoutEffect as useMeasure, useInsertionEffect } from "react";\n' +
        "export function Probe() {\n" +
        "  const { useEffect: useSync, useLayoutEffect } = React;\n" +
        "  useEffect(() => undefined);\n" +
        "  useMeasure(() => undefined);\n" +
        "  useInsertionEffect(() => undefined);\n" +
        "  React.useLayoutEffect(() => undefined);\n" +
        '  Default["useEffect"](() => undefined);\n' +
        "  Named.useEffect(() => undefined);\n" +
        "  useSync(() => undefined);\n" +
        "  useSync(() => undefined);\n" +
        "  useLayoutEffect(() => undefined);\n" +
        "  return null;\n}\n",
    );
    expect(words).toEqual([expect.stringMatching(/holds 9 effects and may keep 0 /)]);
  });

  it("let a listed page keep its count, and refuse one more", async () => {
    const [path, count] = listed[0] ?? ["", 0];
    expect(count).toBeGreaterThan(0);
    expect(await said(path, holding(count))).toEqual([]);
    expect(await said(path, holding(count + 1))).toEqual([
      expect.stringMatching(new RegExp(`holds ${count + 1} effects and may keep ${count} `)),
    ]);
  });

  it("report a file past its count once, at its import, not at an effect that may be old", async () => {
    const [path, count] = listed[0] ?? ["", 0];
    const found = lintProbe(path, "\n" + holding(count + 2)).filter(({ rule }) =>
      rule.startsWith("page-effects/"),
    );
    expect(found.map(({ line, text }) => [line, text])).toEqual([
      [
        2,
        expect.stringMatching(
          new RegExp(
            `^A page holds no new effect: this file holds ${count + 2} effects and may keep ` +
              `${count} \\(`,
          ),
        ),
      ],
    ]);
  });

  it("tell a file listed nowhere that a moved or split file takes its count along", async () => {
    const path = "src/renderer/app/trail/TrailView.tsx";
    expect(await said(path, holding(3))).toEqual([
      expect.stringContaining(
        "holds 3 effects and may keep 0 (page-effects.json, whose total " +
          "scripts/check_changes.py lets only go down). If it was moved, renamed or split off a " +
          `listed file, move that file's count in page-effects.json to "${path}" instead. Else ` +
          "read with useQuery",
      ),
    ]);
    const [listedPath, count] = listed[0] ?? ["", 0];
    expect((await said(listedPath, holding(count + 1))).join()).not.toContain("moved");
  });

  it.each([
    ["is not JSON", "{"],
    ["has no files", '{"about": ""}'],
    ["writes a count as a string", '{"files": {"src/renderer/app/home/Probe.tsx": "1"}}'],
  ])("fail with the file's shape, not a crash, when page-effects.json %s", async (_, text) => {
    const counts = join(mkdtempSync(join(tmpdir(), "page-effects-")), "page-effects.json");
    writeFileSync(counts, text);
    const found = lintProbe("src/renderer/app/home/Probe.tsx", holding(1), [
      `page-effects/no-new-effect: [error, ${JSON.stringify({ counts })}]`,
    ]).filter(({ rule }) => rule.startsWith("page-effects/"));
    expect(found.map(({ text }) => text)).toEqual([
      'page-effects.json is not the shape lint reads: write it as JSON {"about": "<why>", ' +
        '"files": {"src/renderer/app/<file>": <its effects, a whole number above 0>}}.',
    ]);
  });

  it("refuse a count left higher than the file holds, with the count to write", async () => {
    const [path, count] = listed.find(([, each]) => each > 2) ?? ["", 0];
    expect(await said(path, holding(count - 1))).toEqual([
      `page-effects/no-new-effect: This file holds ${count - 1} effects and page-effects.json ` +
        `still lets it keep ${count}: write ${count - 1} for "${path}" there, so the list only ` +
        "goes down.",
    ]);
    expect(await said(path, holding(0))).toEqual([
      `page-effects/no-new-effect: This file holds no effect and page-effects.json still lets ` +
        `it keep ${count}: delete its line "${path}" there, so the list only goes down.`,
    ]);
  });
});

describe("effects in shared hooks", () => {
  const WRAPPER =
    /^page-effects\/no-effect-wrapper: A shared hook names the one outside thing it follows.*callback written in place.*useNow/;

  it.each([
    ["re-exported", 'export { useEffect as useSync } from "react";\n'],
    ["re-exported with all of React", 'export * from "react";\n'],
    ["stored", 'import * as React from "react";\nexport const useSync = React.useEffect;\n'],
    [
      "handed its callback",
      'import { useEffect } from "react";\n' +
        "export function useMount(run: () => void) {\n  useEffect(run, []);\n}\n",
    ],
  ])("refuse an effect hook %s, naming what a shared hook is", async (_, code) => {
    expect(await said("src/renderer/lib/Probe.ts", code)).toEqual([expect.stringMatching(WRAPPER)]);
  });

  it("refuse one re-exported from page code too", async () => {
    expect(
      await said("src/renderer/app/home/sync.ts", 'export { useLayoutEffect } from "react";\n'),
    ).toEqual([expect.stringMatching(WRAPPER)]);
  });

  it("let a hook named for what it follows call one with its callback in place", async () => {
    const code =
      'import * as React from "react";\nimport { useEffect } from "react";\n' +
      "export function useBadge(count: number): React.ReactNode {\n" +
      "  const { useLayoutEffect } = React;\n" +
      "  useEffect(() => window.atlas.dock.setBadge(count), [count]);\n" +
      "  useLayoutEffect(function measure() {\n    window.atlas.dock.setBadge(count);\n  });\n" +
      "  return null;\n}\n";
    expect(await said("src/renderer/lib/Probe.ts", code)).toEqual([]);
  });
});

describe("memos in the renderer", () => {
  it("refuse a hand-written useMemo or useCallback, naming the compiler", async () => {
    const words = await said(
      "src/renderer/app/home/Probe.tsx",
      'import * as React from "react";\nimport { useCallback, useMemo } from "react";\n' +
        "export const probe = [useCallback, useMemo, React.useMemo];\n",
    );
    expect(words).toEqual([
      expect.stringMatching(/^memos\/no-restricted-syntax: React's compiler .*useCallback/),
      expect.stringMatching(/^memos\/no-restricted-syntax: React's compiler .*useCallback/),
      expect.stringMatching(/^memos\/no-restricted-syntax: React's compiler .*useCallback/),
    ]);
  });
});

describe("icons in the renderer", () => {
  it("refuse another icon set, naming Icon", async () => {
    const words = await said(
      "src/renderer/app/home/Probe.tsx",
      'import { Check } from "lucide-react";\nimport { FaBell } from "react-icons/fa";\n' +
        "export const probe = [Check, FaBell];\n",
    );
    expect(words).toEqual([
      expect.stringMatching(/^no-restricted-imports: .*components\/icon\.tsx/),
      expect.stringMatching(/^no-restricted-imports: .*components\/icon\.tsx/),
    ]);
  });

  it("let a file draw old Atlas's own", async () => {
    expect(
      await said(
        "src/renderer/app/home/Probe.tsx",
        'import { Icon } from "@renderer/components/icon";\nexport const probe = Icon;\n',
      ),
    ).toEqual([]);
  });
});

describe("the look of a components/ui control", () => {
  const imports =
    'import { Button } from "../../components/ui/button";\n' +
    'import { Chip } from "../../components/ui/chip";\n';

  it("refuses a className that restyles it, naming a variant or size", async () => {
    const words = await said(
      "src/renderer/app/home/Probe.tsx",
      `${imports}import { cn } from "@renderer/lib/utils";\n` +
        "const ROUND = 'rounded-[12px] px-3';\n" +
        'export const a = <Button className="ml-auto h-7 text-[12px]">Go</Button>;\n' +
        "export const b = (on: boolean) => <Chip className={cn('flex-none', on && 'bg-ink')}>x</Chip>;\n" +
        "export const c = <Button className={ROUND}>Go</Button>;\n",
    );
    expect(words).toEqual([
      expect.stringMatching(
        /^ui-looks\/layout-only: <Button>.*\(h-7 text-\[12px\]\).*Pick a variant or size.*components\/ui\/button\.tsx/,
      ),
      expect.stringMatching(
        /^ui-looks\/layout-only: <Chip>.*\(bg-ink\).*components\/ui\/chip\.tsx/,
      ),
      expect.stringMatching(/^ui-looks\/layout-only: <Button>.*\(rounded-\[12px\] px-3\)/),
    ]);
  });

  it("reads a class string imported from a file beside it", async () => {
    const words = await said(
      "src/renderer/app/settings/Probe.tsx",
      `${imports}import { NOTE } from "./settings-parts";\n` +
        "export const a = <Button className={NOTE}>Go</Button>;\n",
    );
    expect(words).toEqual([expect.stringMatching(/^ui-looks\/layout-only: <Button>.*text-faint/)]);
  });

  it("lets a call site say where it sits, and leaves other components alone", async () => {
    expect(
      await said(
        "src/renderer/app/home/Probe.tsx",
        `${imports}const Row = (p: { className: string }) => <div {...p} />;\n` +
          'export const a = <Button className="md:ml-auto -mt-1 w-full flex-none self-start absolute top-2 right-2 z-10">Go</Button>;\n' +
          'export const b = <Row className="rounded-[12px] bg-ink px-3" />;\n' +
          'export const c = <button data-raw="tile" className="rounded-[12px] bg-ink" />;\n',
      ),
    ).toEqual([]);
  });
});

describe("a raw element drawn as a control", () => {
  it("refuses a raw key, field or the shared classes, naming the control and the kinds", async () => {
    const words = await said(
      "src/renderer/app/home/Probe.tsx",
      'const ROW = "rounded-inset px-3";\n' +
        "export const a = (on: boolean) => (\n" +
        '  <button className={cn("rounded-full px-3 py-1 text-paper", on && "bg-ink")}>Go</button>\n' +
        ");\n" +
        'export const b = <button className="btn btn-quiet btn-sm">Go</button>;\n' +
        "export const c = <textarea className={`${ROW} bg-paper-2`} />;\n" +
        'export const d = <input type="submit" className="h-8 rounded-full hover:bg-paper-3" />;\n' +
        'export const e = <button data-raw="pill" className="rounded-full bg-ink px-3">Go</button>;\n',
    );
    expect(words).toEqual([
      expect.stringMatching(
        /^ui-looks\/raw-control: This raw <button> is drawn as a control \(rounded-full px-3 py-1 bg-ink\)\. Use Button .*data-raw.*"row" for a line/,
      ),
      expect.stringMatching(/^ui-looks\/raw-control: .*\(btn btn-quiet btn-sm\)\. Use Button/),
      expect.stringMatching(
        /^ui-looks\/raw-control: This raw <textarea> .*\(rounded-inset px-3 bg-paper-2\)\. Use Textarea/,
      ),
      expect.stringMatching(/^ui-looks\/raw-control: This raw <input> .*hover:bg-paper-3/),
      expect.stringMatching(/^ui-looks\/raw-control: .*data-raw="pill" isn't a kind it may be/),
    ]);
  });

  it("lets a raw element carry text, layout and a focus or press treatment, or say what it is", async () => {
    expect(
      await said(
        "src/renderer/app/home/Probe.tsx",
        'export const a = <button className="flex w-full gap-2 text-meta text-ink-3 underline hover:text-ink">More</button>;\n' +
          'export const b = <button className="rounded-[6px] px-1 focus-visible:bg-paper-3 active:scale-[0.97]">x</button>;\n' +
          'export const c = <button data-raw="row" className="rounded-inset px-3 py-2 hover:bg-paper-3">Row</button>;\n' +
          'export const d = <button role="tab" className="rounded-full bg-paper-2 px-3">Tab</button>;\n' +
          'export const e = <input type="text" className="rounded-paper border bg-paper px-3" />;\n' +
          'export const f = <select className="rounded-paper border bg-paper px-3" />;\n' +
          'export const g = <button className="border-t border-hair-2 px-4 py-3">Line</button>;\n',
      ),
    ).toEqual([]);
  });

  it("reads what an element says it is when it's written in braces", async () => {
    expect(
      await said(
        "src/renderer/app/home/Probe.tsx",
        'const TAB = "tab";\n' +
          'export const a = <button data-raw={"row"} className="rounded-inset bg-paper-2 px-3">Row</button>;\n' +
          'export const b = <button role={TAB} className="rounded-full bg-paper-2 px-3">Tab</button>;\n' +
          "export const c = (on: boolean) => (\n" +
          '  <button role={on ? "radio" : "tab"} className="rounded-full bg-paper-2 px-3">x</button>\n' +
          ");\n",
      ),
    ).toEqual([]);
  });

  it("takes a fill shown only for a state as that state's treatment", async () => {
    expect(
      await said(
        "src/renderer/app/home/Probe.tsx",
        'export const a = <button aria-pressed="true" className="rounded-full px-3 aria-pressed:bg-ink">On</button>;\n' +
          'export const b = <button className="rounded-inset px-2 aria-selected:bg-paper-3 aria-expanded:shadow-lift">x</button>;\n' +
          'export const c = <button className="rounded-full px-3 data-[state=open]:bg-paper-3">x</button>;\n',
      ),
    ).toEqual([]);
  });

  it("checks a link, anything with role button, and an input whose type is in braces", async () => {
    const words = await said(
      "src/renderer/app/home/Probe.tsx",
      'export const a = <a href="#x" className="rounded-full bg-ink px-3">Go</a>;\n' +
        'export const b = <div role="button" className="rounded-inset bg-paper-2 px-3">Go</div>;\n' +
        'export const c = <span role={"button"} className="h-8 rounded-full shadow-lift">Go</span>;\n' +
        'export const d = <input type={"submit"} className="rounded-full bg-ink px-3" />;\n' +
        'export const e = <a href="#x" className="text-ink underline hover:text-ink-2">Read</a>;\n',
    );
    expect(words).toEqual([
      expect.stringMatching(/^ui-looks\/raw-control: This raw <a> .*Use Button/),
      expect.stringMatching(/^ui-looks\/raw-control: This raw <div> .*Use Button/),
      expect.stringMatching(/^ui-looks\/raw-control: This raw <span> .*Use Button/),
      expect.stringMatching(/^ui-looks\/raw-control: This raw <input> .*Use Button/),
    ]);
  });

  it("leaves the controls themselves to draw their raw elements", async () => {
    expect(
      await said(
        "src/renderer/components/ui/Probe.tsx",
        'export const a = <button className="rounded-full bg-ink px-3">Go</button>;\n',
      ),
    ).toEqual([]);
  });
});

describe("what a window and main say to each other", () => {
  it("refuses Electron's IPC outside answer() and the preload, naming them and the edges", async () => {
    const used =
      'import { ipcMain, ipcRenderer } from "electron";\nexport const m = [ipcMain, ipcRenderer];\n';
    for (const path of ["src/main/Probe.ts", "src/preload/probe.ts"])
      expect(await said(path, used)).toEqual([
        expect.stringMatching(/^no-restricted-imports: .*answer\(\).*src\/preload\/edges\//),
        expect.stringMatching(/^no-restricted-imports: .*answer\(\).*src\/preload\/edges\//),
      ]);
    expect(await said("src/main/answer.ts", used)).toEqual([]);
    expect(await said("src/preload/index.ts", used)).toEqual([]);
  });

  it("refuses a default or namespace import of Electron there, which reaches its IPC too", async () => {
    const whole = [
      'import electron from "electron";\nexport const m = electron.ipcMain;\n',
      'import * as electron from "electron";\nexport const m = electron.ipcMain;\n',
    ];
    for (const code of whole)
      for (const path of ["src/main/Probe.ts", "src/preload/probe.ts"])
        expect(await said(path, code)).toEqual([
          expect.stringMatching(/^no-restricted-imports: .*answer\(\).*import \{ app \}/),
        ]);
    expect(await said("src/main/answer.ts", whole[0] ?? "")).toEqual([]);
  });

  it("refuses main telling a window on a bare channel name, naming tell and the edge", async () => {
    const words = await said(
      "src/main/Probe.ts",
      'export const a = (w) => w.webContents.send("atlas:wake");\n' +
        'export const b = (page) => page.send("compose:heard", 1);\n' +
        'export const c = (socket) => socket.send(JSON.stringify({ type: "hello" }));\n',
    );
    expect(words).toEqual([
      expect.stringMatching(/^edges\/no-restricted-syntax: .*tell\(.*src\/preload\/edges\//),
      expect.stringMatching(/^edges\/no-restricted-syntax: .*tell\(.*src\/preload\/edges\//),
    ]);
  });

  it("lets the renderer take an edge's types, never its values", async () => {
    const words = await said(
      "src/renderer/app/home/Probe.ts",
      'import { composeEdge } from "../../../preload/edges/compose";\n' +
        'import { custom } from "../../../preload/edge";\n' +
        'import type { Pipe } from "../../../preload/edge";\n' +
        "export const c = [composeEdge, custom];\nexport type P = Pipe;\n",
    );
    expect(words).toEqual([
      expect.stringMatching(/^no-restricted-imports: .*window\.atlas/),
      expect.stringMatching(/^no-restricted-imports: .*window\.atlas/),
    ]);
  });
});

describe("dates and numbers in words", () => {
  it("refuse one formatted in the computer's language, naming en-US", async () => {
    const words = await said(
      "src/renderer/app/home/Probe.ts",
      "const at = new Date(0);\n" +
        'export const a = at.toLocaleDateString(undefined, { month: "short" });\n' +
        'export const b = at.toLocaleString([], { hour: "numeric" });\n' +
        "export const c = (1000).toLocaleString();\n" +
        'export const d = new Intl.DateTimeFormat(undefined, { weekday: "short" });\n' +
        "export const e = Intl.NumberFormat().format(1000);\n",
    );
    expect(words).toEqual(
      Array.from({ length: 5 }, () =>
        expect.stringMatching(/^locales\/no-restricted-syntax: .*"en-US"/),
      ),
    );
  });

  it("let one name its language, and the computer's time zone be read", async () => {
    expect(
      await said(
        "src/shared/Probe.ts",
        "const at = new Date(0);\n" +
          'export const a = at.toLocaleDateString("en-US", { month: "short" });\n' +
          'export const b = new Intl.DateTimeFormat("en-US").format(at);\n' +
          "export const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;\n",
      ),
    ).toEqual([]);
  });
});

describe("processes main starts", () => {
  it("refuse one that would open a console window on Windows, naming windowsHide", async () => {
    const words = await said(
      "src/main/Probe.ts",
      'import { execFile, spawn as start } from "node:child_process";\n' +
        'import * as children from "child_process";\n' +
        'import { promisify } from "node:util";\n' +
        "const run = promisify(execFile);\n" +
        'export const a = () => start("uv", ["sync"], { stdio: "ignore" });\n' +
        'export const b = () => execFile("tar", ["-xzf", "x"], () => undefined);\n' +
        'export const c = () => children.execFileSync("taskkill", [], { windowsHide: false });\n' +
        'export const d = () => run("powershell.exe", [], { timeout: 5 });\n' +
        "export const e = (wrap: (f: unknown) => void) => wrap(execFile);\n",
    );
    expect(words).toEqual([
      ...Array.from({ length: 4 }, () =>
        expect.stringMatching(
          /^hidden-consoles\/windows-hide: .*console window.*windowsHide: true/,
        ),
      ),
      expect.stringMatching(/^hidden-consoles\/windows-hide: .*passed on/),
    ]);
  });

  it("let one that hides its console start, however its options are written", async () => {
    expect(
      await said(
        "src/main/Probe.ts",
        'import { execFile, spawn } from "node:child_process";\n' +
          'import { promisify } from "node:util";\n' +
          "const run = promisify(execFile);\n" +
          "const options = { timeout: 5 };\n" +
          'export const a = () => spawn("uv", [], { ...options, windowsHide: true });\n' +
          'export const b = () => run("powershell.exe", [], { windowsHide: true });\n',
      ),
    ).toEqual([]);
  });
});

describe("reads asked again on a timer", () => {
  it("refuse a query that retries or polls, naming Try again", async () => {
    const words = await said(
      "src/renderer/api/probe.ts",
      'import { queryOptions, useQuery } from "@tanstack/react-query";\n' +
        "declare const read: () => Promise<number>;\n" +
        'export const a = () => useQuery({ queryKey: ["a"], queryFn: read, retry: 3 });\n' +
        "export const b = () => useQuery({ ...kept(), refetchInterval: 5000 });\n" +
        'export const c = queryOptions({ queryKey: ["c"], queryFn: read, refetchInterval: () => 1 });\n' +
        "export const D = { retry: (tries: number) => tries < 3, retryDelay: 1000 };\n" +
        "declare function kept(): object;\n",
    );
    expect(words).toEqual(
      Array.from({ length: 4 }, () =>
        expect.stringMatching(/^query-reads\/no-restricted-syntax: .*Try again/),
      ),
    );
  });

  it("refuse a timer handed through followed or built into spread options", () => {
    const words = said(
      "src/renderer/api/probe.ts",
      'import { queryOptions } from "@tanstack/react-query";\n' +
        'import { followed } from "./followed-pages";\n' +
        'import { kept } from "./page-copy";\n' +
        "declare const read: () => Promise<number>;\n" +
        "declare const every: number;\n" +
        'export const a = queryOptions({ queryKey: ["a"], queryFn: read, ...followed("money", 30_000) });\n' +
        'export const b = queryOptions({ queryKey: ["b"], queryFn: read, ...followed(["model"], () => 60_000) });\n' +
        "export const c = (on: boolean) => ({ ...kept, refetchInterval: on ? every : false });\n" +
        "export const d = <O extends object>(options: O) => ({ ...options, refetchInterval: () => 1 });\n" +
        "export const e = { ...kept, retry: 3 };\n" +
        'export const f = { ...followed("trail"), retry: 2 };\n',
    );
    expect(words).toEqual(
      Array.from({ length: 6 }, () =>
        expect.stringMatching(/^query-reads\/no-restricted-syntax: .*Try again/),
      ),
    );
  });

  it("let a read be followed with no timer", () => {
    expect(
      said(
        "src/renderer/api/probe.ts",
        'import { queryOptions } from "@tanstack/react-query";\n' +
          'import { followed } from "./followed-pages";\n' +
          'import { kept } from "./page-copy";\n' +
          "declare const read: () => Promise<number>;\n" +
          'export const a = queryOptions({ queryKey: ["a"], queryFn: read, ...followed("trail") });\n' +
          'export const b = queryOptions({ queryKey: ["b"], queryFn: read, ...followed("money", false) });\n' +
          "export const c = { ...kept, retry: false };\n",
      ),
    ).toEqual([]);
  });

  it("let a query not retry, and a hook hand back its Try again", async () => {
    expect(
      await said(
        "src/renderer/api/probe.ts",
        'import { useQuery } from "@tanstack/react-query";\n' +
          "declare const read: () => Promise<number>;\n" +
          "export function useProbe() {\n" +
          '  const query = useQuery({ queryKey: ["a"], queryFn: read, retry: false });\n' +
          "  return { failed: query.isError, retry: () => void query.refetch() };\n" +
          "}\n",
      ),
    ).toEqual([]);
  });

  // READS_AGAIN only shrinks: a file that no longer asks a read again leaves it.
  const config: unknown = JSON.parse(
    readFileSync(new URL("../.oxlintrc.json", import.meta.url), "utf8").replace(/^\/\/.*\n/, ""),
  );
  const overrides = isRecord(config) && Array.isArray(config.overrides) ? config.overrides : [];
  const readsAgain = overrides.flatMap((override: unknown) =>
    isRecord(override) &&
    isRecord(override.rules) &&
    override.rules["query-reads/no-restricted-syntax"] === "off" &&
    Array.isArray(override.files)
      ? override.files.filter((file): file is string => typeof file === "string")
      : [],
  );

  it.each(readsAgain)("still find %s asking a read again, or it leaves READS_AGAIN", (file) => {
    const code = readFileSync(new URL(`../${file}`, import.meta.url), "utf8");
    const elsewhere = file.replace(/\/([^/]+)$/, "/probe-$1");
    expect(
      said(elsewhere, code).filter((words) => words.startsWith("query-reads/")),
      `${file} asks no read again now: take it out of READS_AGAIN in lint/config.mjs`,
    ).not.toEqual([]);
  });
});

describe("waits in tests", () => {
  it("refuse a wait whose callback waits itself, naming getBy", async () => {
    const words = await said(
      "tests/renderer/probe.test.tsx",
      'import { screen, waitFor } from "@testing-library/react";\n' +
        'import { expect, it } from "vitest";\n' +
        'import { eventually } from "./eventually";\n' +
        "declare const later: () => Promise<void>;\n" +
        'it("waits", async () => {\n' +
        '  await waitFor(async () => expect(await screen.findByText("Saved")).toBeVisible());\n' +
        '  await eventually(() => screen.findAllByRole("row"));\n' +
        "  await eventually(async () => {\n" +
        "    await later();\n" +
        "  });\n" +
        "});\n",
    );
    expect(words).toEqual(
      Array.from({ length: 3 }, () =>
        expect.stringMatching(/^tests\/wait-reads-at-once: .*read it at once with getBy/),
      ),
    );
  });

  it("refuse a fully fake clock in a test that types after it, naming toFake Date", async () => {
    const words = await said(
      "tests/renderer/probe.test.tsx",
      'import userEvent from "@testing-library/user-event";\n' +
        'import { beforeEach, describe, it, vi } from "vitest";\n' +
        "declare const box: HTMLElement;\n" +
        'it("types", async () => {\n' +
        "  vi.useFakeTimers();\n" +
        "  const user = userEvent.setup();\n" +
        '  await user.type(box, "Hi");\n' +
        "});\n" +
        'describe("clicks", () => {\n' +
        "  beforeEach(() => vi.useFakeTimers({ now: 0 }));\n" +
        '  it("clicks", async () => {\n' +
        "    await userEvent.click(box);\n" +
        "  });\n" +
        "});\n",
    );
    expect(words).toEqual(
      Array.from({ length: 2 }, () =>
        expect.stringMatching(/^tests\/typing-fakes-the-date: .*\{ toFake: \["Date"\] \}/),
      ),
    );
  });

  it("let a test that types fake only the date, and one that doesn't type fake the clock", async () => {
    expect(
      await said(
        "tests/renderer/probe.test.tsx",
        'import userEvent from "@testing-library/user-event";\n' +
          'import { it, vi } from "vitest";\n' +
          "declare const box: HTMLElement;\n" +
          'it("types on a fake date", async () => {\n' +
          '  vi.useFakeTimers({ toFake: ["Date"] });\n' +
          '  await userEvent.type(box, "Hi");\n' +
          "});\n" +
          'it("types on a clock that moves", async () => {\n' +
          "  vi.useFakeTimers({ shouldAdvanceTime: true });\n" +
          '  await userEvent.type(box, "Hi");\n' +
          "});\n" +
          'it("types, then waits on a fake clock", async () => {\n' +
          "  const user = userEvent.setup();\n" +
          '  await user.type(box, "Hi");\n' +
          "  vi.useFakeTimers();\n" +
          "  vi.advanceTimersByTime(5_000);\n" +
          "});\n" +
          'it("fakes the clock and types after a real one is back", async () => {\n' +
          "  vi.useFakeTimers();\n" +
          "  vi.useRealTimers();\n" +
          "  await userEvent.click(box);\n" +
          "});\n" +
          'it("never types", () => {\n' +
          "  vi.useFakeTimers();\n" +
          "});\n",
      ),
    ).toEqual([]);
  });

  it("let a wait read at once, and a function inside it wait", async () => {
    expect(
      await said(
        "tests/renderer/probe.test.tsx",
        'import { screen, waitFor } from "@testing-library/react";\n' +
          'import { expect, it } from "vitest";\n' +
          'it("reads", async () => {\n' +
          '  await waitFor(() => expect(screen.getByText("Saved")).toBeVisible());\n' +
          '  expect(await screen.findByText("Saved")).toBeVisible();\n' +
          "  await waitFor(() => {\n" +
          '    const later = async () => screen.findByText("Saved");\n' +
          "    expect(later).toBeDefined();\n" +
          "  });\n" +
          "});\n",
      ),
    ).toEqual([]);
  });
});
