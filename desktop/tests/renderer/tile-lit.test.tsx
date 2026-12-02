// One tile lit in the window at a time (DESIGN-ROUND-START-TILES 10, H14; lib/keyboard-focus.ts's
// `useTileLit`): keyboard-led with a tile holding focus, that tile; otherwise the tile under the
// pointer. The same rule on a start, a connect key, a noticed tile and a board tile.
import { act, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ListedStarter } from "../../src/renderer/app/work/areas";
import { areaById } from "../../src/renderer/app/work/areas";
import { BoardTile } from "../../src/renderer/app/work/board/Tile";
import { ConnectTile } from "../../src/renderer/app/work/ConnectTile";
import { Noticed } from "../../src/renderer/app/work/Noticed";
import { StarterTile } from "../../src/renderer/app/work/StarterTile";
import { draw } from "./board-fixtures";
import { connector, quiet } from "./work-fixtures";

const starter = (title: string): ListedStarter => ({
  id: title,
  skill: "prospecting",
  kind: "people",
  title,
  say: "Find me ",
  whole: false,
  acts: false,
  canRun: true,
  needsName: null,
});

/** A kind of tile: draws two of it, and says where the pointer rests on one. */
interface Kind {
  name: string;
  draw: () => void;
  /** The element that takes the pointer's enter and leave. */
  pointerOn: (key: HTMLElement) => HTMLElement;
}

const rail = (children: ReactNode) => (
  <>
    <nav>
      <button type="button">Rail</button>
    </nav>
    {children}
  </>
);

const KINDS: Kind[] = [
  {
    name: "a start key",
    draw: () =>
      render(
        rail(
          <ul>
            {["First start", "Second start"].map((title) => (
              <StarterTile
                key={title}
                starter={starter(title)}
                mark="people"
                pinned={false}
                isNew={false}
                app={null}
                made={null}
                waits={false}
                onStart={vi.fn()}
                onConnect={vi.fn()}
                onPin={vi.fn()}
              />
            ))}
          </ul>,
        ),
      ),
    pointerOn: (key) => key.closest("li") as HTMLElement,
  },
  {
    name: "a connect key",
    draw: () =>
      render(
        rail(
          <ul>
            <ConnectTile
              app={connector("instantly", "First app", "outreach", "off")}
              onOpen={vi.fn()}
            />
            <ConnectTile
              app={connector("lemlist", "Second app", "outreach", "off")}
              onOpen={vi.fn()}
            />
          </ul>,
        ),
      ),
    pointerOn: (key) => key,
  },
  {
    name: "a noticed tile",
    draw: () => {
      const sales = areaById("sales");
      if (!sales) throw new Error("table");
      // Two tiles from a fixture: the engine's own sample has one.
      draw(
        rail(
          <Noticed
            area={sales}
            openings={[quiet("first", "First noticed."), quiet("second", "Second noticed.")]}
            columns={4}
          />,
        ),
      );
    },
    pointerOn: (key) => key,
  },
  {
    name: "a board tile",
    draw: () =>
      render(
        rail(
          <ul>
            {["First tile", "Second tile"].map((label) => (
              <BoardTile key={label} tile="read" id={label} label={label} onOpen={vi.fn()}>
                {label}
              </BoardTile>
            ))}
          </ul>,
        ),
      ),
    pointerOn: (key) => key,
  },
];

const names: Record<string, [string, string]> = {
  "a start key": ["First start", "Second start"],
  "a connect key": ["First app", "Second app"],
  "a noticed tile": ["First noticed.", "Second noticed."],
  "a board tile": ["First tile", "Second tile"],
};

/** The tiles drawn lit now: each kind lights its `[data-tile-cell]` with `.raise`. */
const litNow = () =>
  [...document.querySelectorAll("[data-tile-cell].raise")].map(
    (cell) => cell.closest("button")?.getAttribute("aria-label") ?? "",
  );

afterEach(() => {
  delete document.documentElement.dataset.keyboard;
});

describe.each(KINDS)("$name: one tile lit in the window (H14)", (kind) => {
  const [first, second] = names[kind.name] ?? ["", ""];
  const keys = () => [
    screen.getByRole("button", { name: first }),
    screen.getByRole("button", { name: second }),
  ];

  it("keyboard-led, the pointer resting on the second while the first takes focus: exactly the first", () => {
    kind.draw();
    const [one, two] = keys();
    fireEvent.pointerEnter(kind.pointerOn(two as HTMLElement));
    document.documentElement.dataset.keyboard = "";
    act(() => one?.focus());
    expect(litNow()).toEqual([first]);
  });

  it("not keyboard-led, the same: exactly the second, under the pointer", () => {
    kind.draw();
    const [one, two] = keys();
    fireEvent.pointerEnter(kind.pointerOn(two as HTMLElement));
    act(() => one?.focus());
    expect(litNow()).toEqual([second]);
  });

  it("keyboard-led with focus on the rail: the tile under the pointer", () => {
    kind.draw();
    const [, two] = keys();
    fireEvent.pointerEnter(kind.pointerOn(two as HTMLElement));
    document.documentElement.dataset.keyboard = "";
    act(() => screen.getByRole("button", { name: "Rail" }).focus());
    expect(litNow()).toEqual([second]);
  });

  it("the light moves as the keyboard flag comes and goes, focus and pointer unmoved", async () => {
    kind.draw();
    const [one, two] = keys();
    fireEvent.pointerEnter(kind.pointerOn(two as HTMLElement));
    act(() => one?.focus());
    expect(litNow()).toEqual([second]);
    await act(async () => {
      document.documentElement.dataset.keyboard = "";
    });
    expect(litNow()).toEqual([first]);
    await act(async () => {
      delete document.documentElement.dataset.keyboard;
    });
    expect(litNow()).toEqual([second]);
  });
});
