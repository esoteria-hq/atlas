// R121 (RULINGS-R5-VERDICT, with the steward's change 5): one rule for what scrolls into view. An
// arrow moves the list by the least needed, at once, and focus itself never scrolls (W14: it
// centred the row, half a screen at 840 px); nothing rests under a pinned label (W6); an opened card
// keeps 20 px under its light where the window allows; a lit card brought in from above rests
// under the label, in one move; under Reduce Motion every move is at once.
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ROVING_ROW, useRovingList } from "../../src/renderer/components/use-roving-list";
import { brought, scrollTarget } from "../../src/renderer/lib/scroll-into-view";

afterEach(() => {
  vi.restoreAllMocks();
  brought.watch = null;
});

const box = (top: number, bottom: number) =>
  ({ top, bottom, height: bottom - top, left: 0, right: 100, width: 100 }) as DOMRect;

/** A pane (`main`) 500 px tall, scrolled to `scroll`, with a pinned label 36 px tall at its top
 * and a row whose top sits `rowTop` px down the pane's content. */
function pane(scroll: number, rowTop: number) {
  document.body.innerHTML = `<main style="overflow:auto"><section><h2 data-section-label style="position:sticky;top:0">Today</h2><div><button id="row">Row</button></div></section></main>`;
  const main = document.querySelector("main") as HTMLElement;
  main.scrollTop = scroll;
  Object.defineProperty(main, "scrollTop", { value: scroll, writable: true, configurable: true });
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    if (this.tagName === "MAIN") return box(0, 500);
    if (this.tagName === "H2") return box(0, 36);
    if (this.id === "row") return box(rowTop - scroll, rowTop - scroll + 44);
    return box(0, 0);
  });
  return document.getElementById("row") as HTMLElement;
}

describe("the shared least move", () => {
  it("never leaves a row under the pinned label: it rests 8 px under it (W6)", () => {
    // The row's top is 20 px down the view, under the 36 px label.
    const row = pane(300, 320);
    expect(scrollTarget(row)).toBe(320 - 36 - 8);
  });

  it("brings a row below the foot up by the least, 12 px clear, never to the middle", () => {
    const row = pane(0, 480);
    expect(scrollTarget(row)).toBe(480 + 44 + 12 - 500);
  });

  it("leaves a row that already shows clear where it is", () => {
    const row = pane(0, 200);
    expect(scrollTarget(row)).toBeNull();
  });
});

function Rows() {
  const walk = useRovingList<HTMLDivElement>({ fromRest: true });
  return (
    <main>
      <div ref={walk.ref} onKeyDown={walk.onKeyDown} onFocus={walk.onFocus}>
        {["One", "Two", "Three"].map((name) => (
          <button key={name} type="button" {...ROVING_ROW}>
            {name}
          </button>
        ))}
      </div>
    </main>
  );
}

describe("an arrow", () => {
  it("moves focus without the browser's own scroll, and asks the shared move at once (W14)", () => {
    const focus = vi.spyOn(HTMLElement.prototype, "focus");
    const moves: boolean[] = [];
    brought.watch = (_, smooth) => moves.push(smooth);
    render(<Rows />);
    fireEvent.keyDown(document.body, { key: "ArrowDown" });
    fireEvent.keyDown(screen.getByRole("button", { name: "One" }), { key: "ArrowDown" });
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Two" }));
    expect(focus).toHaveBeenLastCalledWith({ preventScroll: true });
    expect(moves).toEqual([false, false]);
  });
});

// D-b4 (VERIFY-R5b; R121 amended at checkpoint 13): one press moves the pane by no more than the
// height of the thing it lands on plus 24 px. Crossing from Today's first row up into Now (a
// pinned label and the gap above it between them) moved 107 px onto a 44 px row: the press onto
// Today's first row now also moves toward the row across the label, within its own cap.
describe("an arrow across a section", () => {
  /** Now (its label, then a row at 400) and Today (its label at 480, rows at 506 and 550), in a
   * pane 300 px tall scrolled to `scroll`; each label 26 px tall and pinned at the top. */
  function sections(scroll: number) {
    document.body.innerHTML = `<main><section id="now"><h2 data-section-label style="position:sticky;top:0">Now</h2><button id="post">Post</button></section><section id="today"><h2 data-section-label style="position:sticky;top:0">Today</h2><button id="first">First</button><button id="second">Second</button><button id="third">Third</button></section></main>`;
    const main = document.querySelector("main") as HTMLElement;
    let at = scroll;
    Object.defineProperty(main, "scrollTop", {
      get: () => at,
      set: (to: number) => (at = to),
      configurable: true,
    });
    main.scrollTo = ((options: ScrollToOptions) =>
      (at = options.top ?? at)) as typeof main.scrollTo;
    const content: Record<string, number> = { post: 400, first: 506, second: 550, third: 594 };
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (
      this: Element,
    ) {
      if (this.tagName === "MAIN") return box(0, 300);
      if (this.tagName === "H2") return box(0, 26);
      const top = content[this.id];
      return top === undefined ? box(0, 0) : box(top - at, top - at + 44);
    });
    const row = (id: string) => document.getElementById(id) as HTMLElement;
    return { main, row, at: () => at };
  }

  it("never moves more than the landed row's height plus 24 px on either press", async () => {
    const { arrowIntoView } = await import("../../src/renderer/lib/scroll-into-view");
    // Second rests 8 px under Today's pinned label; First shows 17 px down, under the label.
    const pane = sections(489);
    const moves: number[] = [];
    for (const [to, ahead] of [
      ["first", "post"],
      ["post", undefined],
    ] as const) {
      const was = pane.at();
      arrowIntoView(pane.row(to), ahead ? [pane.row(ahead)] : []);
      moves.push(was - pane.at());
    }
    for (const move of moves) expect(move).toBeLessThanOrEqual(44 + 24);
    // Each landed row is whole and clear of the pinned label (R121 a).
    expect(pane.row("post").getBoundingClientRect().top).toBeGreaterThanOrEqual(26 + 8);
    expect(moves).toEqual([68, 55]);
  });

  it("starts toward the next section two rows ahead, so three presses up each stay in their cap", async () => {
    const { arrowIntoView } = await import("../../src/renderer/lib/scroll-into-view");
    // Third rests 8 px under Today's pinned label (840x560's walk up).
    const pane = sections(594 - 34);
    const moves: number[] = [];
    for (const [to, aheads] of [
      ["second", ["first", "post"]],
      ["first", ["post"]],
      ["post", []],
    ] as const) {
      const was = pane.at();
      arrowIntoView(
        pane.row(to),
        aheads.map((id) => pane.row(id)),
      );
      moves.push(was - pane.at());
    }
    for (const move of moves) expect(move).toBeLessThanOrEqual(44 + 24);
    expect(moves).toEqual([68, 68, 58]);
  });
});
