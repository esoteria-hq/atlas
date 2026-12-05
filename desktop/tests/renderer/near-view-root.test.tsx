// A tile that reads ahead of view asks the page's own scroller, not the window (steward N-7, row
// A-NEAR): the shell's `main` scrolls, so an observer of the window sees every tile as near or none.
// Each tile keeps its own margin. And a guard: an observer under app/ with a margin and no root
// fails, but for the files allowed with a reason.
import { globSync, readFileSync } from "node:fs";
import { join, sep } from "node:path";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PieceTile, piecesFrom } from "../../src/renderer/app/make";
import { ListTile } from "../../src/renderer/app/work/board/ListTile";
import { act } from "@testing-library/react";
import type { McpAppCard, McpAppPage } from "../../src/contract/generated";
import { NearView } from "../../src/renderer/app/views/ViewCard";
import type { ViewKeeper } from "../../src/renderer/app/views/view-keeper";
import { StarterTile } from "../../src/renderer/app/work/StarterTile";
import type { ListedStarter } from "../../src/renderer/app/work/areas";
import { draw, file, must, NOW } from "./board-fixtures";

interface Asked {
  options: IntersectionObserverInit | undefined;
  observed: Element[];
  disconnected: boolean;
}

let asked: Asked[] = [];

beforeEach(() => {
  asked = [];
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      private readonly one: Asked;
      constructor(_: IntersectionObserverCallback, options?: IntersectionObserverInit) {
        this.one = { options, observed: [], disconnected: false };
        asked.push(this.one);
      }
      observe(el: Element) {
        this.one.observed.push(el);
      }
      disconnect() {
        this.one.disconnected = true;
      }
    },
  );
});

afterEach(() => vi.unstubAllGlobals());

const starter: ListedStarter = {
  id: "ad",
  skill: "ad",
  kind: "content",
  title: "An ad",
  say: "Write me an ad for ",
  whole: false,
  acts: false,
  canRun: true,
  needsName: null,
};

const TILES: [string, () => ReactNode, string][] = [
  [
    "PieceTile",
    () => (
      <PieceTile
        piece={must(piecesFrom([file("f1", "Launch.pptx", "chat-m")], [])[0])}
        now={NOW}
        showSize={false}
        onOpen={() => {}}
      />
    ),
    "100% 0px",
  ],
  [
    "ListTile",
    () => (
      <ListTile
        piece={must(piecesFrom([file("s1", "Leads.xlsx", "chat-c1")], [])[0])}
        now={NOW}
        onOpen={() => {}}
      />
    ),
    `${window.innerHeight}px 0px`,
  ],
];

describe("a tile's near-view observer", () => {
  it.each(TILES)("%s asks its closest main, with its own margin", (_, tile, margin) => {
    const { container } = draw(<main>{tile()}</main>);
    const main = must(container.querySelector("main"));
    expect(asked).toHaveLength(1);
    expect(asked[0]?.options?.root).toBe(main);
    expect(asked[0]?.options?.rootMargin).toBe(margin);
    expect(main.contains(asked[0]?.observed[0] ?? null)).toBe(true);
  });

  it.each(TILES)("%s asks the window when it sits in no main", (_, tile) => {
    draw(tile());
    expect(asked).toHaveLength(1);
    expect(asked[0]?.options?.root).toBeNull();
  });
});

/** Files whose observer has a margin and rightly asks the window or is not measured yet. */
const ALLOWED: Record<string, string> = {
  "documents/DocumentReader.tsx": "its negative margin means the window itself",
};

const APP = join(__dirname, "..", "..", "src", "renderer", "app");
/** The shared hooks a page's observer may move into (`lib/use-near-view.ts`), guarded the same. */
const LIB = join(__dirname, "..", "..", "src", "renderer", "lib");

/** Every `new IntersectionObserver(...)` call in `code` that names a rootMargin and no root. */
function marginsWithNoRoot(code: string): string[] {
  const found: string[] = [];
  for (const match of code.matchAll(/new IntersectionObserver\(/g)) {
    // The call's arguments: up to the parenthesis that closes it.
    let depth = 0;
    let end = match.index;
    for (let i = match.index + match[0].length - 1; i < code.length; i += 1) {
      if (code[i] === "(") depth += 1;
      else if (code[i] === ")") depth -= 1;
      if (depth === 0) {
        end = i;
        break;
      }
    }
    const call = code.slice(match.index, end + 1);
    if (/\brootMargin\b/.test(call) && !/\broot\b(?!Margin)/.test(call)) found.push(call);
  }
  return found;
}

describe("a start key reads ahead of nothing (DESIGN-ROUND-START-TILES 2.1, C4)", () => {
  it("asks no observer, even for a start that made a picture: it draws no peek", () => {
    draw(
      <main>
        <ul>
          <StarterTile
            starter={starter}
            mark="doc"
            pinned={false}
            isNew={false}
            app={null}
            made={{
              kind: "picture",
              file: { id: "p1", name: "ad.png", media_type: "image/png" },
              at: NOW,
            }}
            waits={false}
            onStart={() => {}}
            onConnect={() => {}}
            onPin={() => {}}
          />
        </ul>
      </main>,
    );
    expect(asked).toHaveLength(0);
  });
});

describe("a chat's view card asks its own nearest scroller (FIX-SPEC-VISUAL M-25)", () => {
  const card = { id: "v1", server: "Linear" } as unknown as McpAppCard;
  const page = {} as McpAppPage;
  const keeper = { has: () => false } as unknown as ViewKeeper;
  const view = () => <NearView card={card} page={page} keeper={keeper} onOpenBeside={() => {}} />;
  /** The holder in a section in `main`, each scrolling or not. */
  const mount = (main: boolean, section: boolean) =>
    draw(
      <main style={{ overflowY: main ? "auto" : "visible" }}>
        <section data-testid="section" style={{ overflowY: section ? "auto" : "visible" }}>
          {view()}
        </section>
      </main>,
    );

  it("asks the transcript's scrolling section, inside a scrolling main", () => {
    const { container } = mount(true, true);
    expect(asked).toHaveLength(1);
    expect(asked[0]?.options?.root).toBe(container.querySelector("section"));
    expect(asked[0]?.options?.rootMargin).toBe("200% 0px 200% 0px");
  });

  it("asks main when the section does not scroll", () => {
    const { container } = mount(true, false);
    expect(asked[0]?.options?.root).toBe(container.querySelector("main"));
  });

  it("asks the window when nothing scrolls", () => {
    mount(false, false);
    expect(asked[0]?.options?.root).toBeNull();
  });

  it("asks again, with the scroller found anew, when the window crosses 900 px", () => {
    const listeners: (() => void)[] = [];
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: false,
      media: query,
      addEventListener: (_: string, listener: () => void) => listeners.push(listener),
      removeEventListener: () => undefined,
    }));
    const { container } = mount(true, true);
    expect(asked).toHaveLength(1);
    const section = must(container.querySelector<HTMLElement>("section"));
    section.style.overflowY = "visible";
    act(() => listeners.forEach((listener) => listener()));
    expect(asked).toHaveLength(2);
    expect(asked[0]?.disconnected).toBe(true);
    expect(asked[1]?.options?.root).toBe(container.querySelector("main"));
    expect(asked[1]?.observed).toHaveLength(1);
  });
});

describe("near-view observers under app/ and lib/ (drift 44)", () => {
  const files = [
    ...globSync("**/*.{ts,tsx}", { cwd: APP }),
    ...globSync("**/*.{ts,tsx}", { cwd: LIB }).map((f) => join("..", "lib", f)),
  ].map((f) => f.split(sep).join("/"));

  it("finds the observers", () => {
    const withOne = files.filter((f) =>
      readFileSync(join(APP, f), "utf8").includes("new IntersectionObserver"),
    );
    expect(withOne.length).toBeGreaterThanOrEqual(5);
  });

  it.each(files.filter((f) => !Object.hasOwn(ALLOWED, f)))(
    "%s gives every observer with a margin its root",
    (f) => {
      expect(marginsWithNoRoot(readFileSync(join(APP, f), "utf8"))).toEqual([]);
    },
  );

  it("catches a planted margin with no root, and passes one with its root", () => {
    const planted = `const seen = new IntersectionObserver(([e]) => f(e), {\n  rootMargin: "100% 0px",\n});`;
    expect(marginsWithNoRoot(planted)).toHaveLength(1);
    const fixed = `const seen = new IntersectionObserver(([e]) => f(e), {\n  root: el.closest("main"),\n  rootMargin: "100% 0px",\n});`;
    expect(marginsWithNoRoot(fixed)).toEqual([]);
    const shorthand = `new IntersectionObserver(cb, { root, rootMargin: NEAR })`;
    expect(marginsWithNoRoot(shorthand)).toEqual([]);
  });

  it("allows only files that still have such an observer", () => {
    for (const f of Object.keys(ALLOWED))
      expect(marginsWithNoRoot(readFileSync(join(APP, f), "utf8")).length).toBeGreaterThan(0);
  });
});
