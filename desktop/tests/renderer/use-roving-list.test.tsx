// The keyboard model of REDESIGN-R5 3.3 on a list (components/use-roving-list.ts): from rest
// ArrowDown enters the list (at the lit card when it is a stop), a grid walks by tile and by line,
// and Escape on a row lets go of it.
import { act, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import {
  ROVING_ROW,
  useFromRest,
  useRovingList,
} from "../../src/renderer/components/use-roving-list";
import { WORK_LIT } from "../../src/renderer/components/lit-card";
import { SearchField } from "../../src/renderer/components/ui/search-field";

function Rows({
  lit,
  columns = false,
  work = false,
}: {
  lit?: string;
  columns?: boolean;
  /** The lit card is a Work page's: marked, with no dot light. */
  work?: boolean;
}) {
  const walk = useRovingList<HTMLDivElement>({ fromRest: true, columns });
  return (
    <div ref={walk.ref} onKeyDown={walk.onKeyDown} onFocus={walk.onFocus}>
      {["One", "Two", "Three", "Four"].map((name) =>
        name === lit ? (
          <div key={name} {...(work ? WORK_LIT : { className: "dotlight" })}>
            <section {...ROVING_ROW} aria-label={name} />
          </div>
        ) : (
          <button key={name} type="button" {...ROVING_ROW}>
            {name}
          </button>
        ),
      )}
    </div>
  );
}

const press = (key: string, on: Element | Window = window) =>
  fireEvent.keyDown(on === window ? document.body : (on as Element), { key });
const focused = () => document.activeElement;

describe("from rest", () => {
  it("ArrowDown enters the list at its first stop; ArrowUp before then does nothing", () => {
    render(<Rows />);
    press("ArrowUp");
    expect(focused()).toBe(document.body);
    press("ArrowDown");
    expect(focused()).toBe(screen.getByRole("button", { name: "One" }));
  });

  it("enters at the lit card when it is one of the stops", () => {
    render(<Rows lit="Three" />);
    press("ArrowDown");
    expect(focused()).toBe(screen.getByRole("region", { name: "Three" }));
  });

  it("enters at a Work page's lit card, found by Work's marker with no dot light", () => {
    render(<Rows lit="Three" work />);
    expect(document.querySelector(".dotlight")).toBeNull();
    press("ArrowDown");
    expect(focused()).toBe(screen.getByRole("region", { name: "Three" }));
  });

  it("takes nothing while a dialog holds the window", () => {
    render(
      <>
        <Rows />
        <div role="dialog" />
      </>,
    );
    press("ArrowDown");
    expect(focused()).toBe(document.body);
  });

  it("keeps its place on Escape (Rule B), and returns to the stop last focused from rest", () => {
    render(<Rows />);
    press("ArrowDown");
    press("ArrowDown", focused() as Element);
    expect(focused()).toBe(screen.getByRole("button", { name: "Two" }));
    press("Escape", focused() as Element);
    expect(focused()).toBe(screen.getByRole("button", { name: "Two" }));
    act(() => (focused() as HTMLElement).blur());
    press("ArrowUp");
    expect(focused()).toBe(screen.getByRole("button", { name: "Two" }));
  });
});

describe("a grid", () => {
  it("goes tile to tile across and to the nearest tile on the next line down", () => {
    render(<Rows columns />);
    // Two tiles a line: One Two / Three Four.
    const boxes: Record<string, [number, number]> = {
      One: [0, 0],
      Two: [0, 200],
      Three: [60, 0],
      Four: [60, 200],
    };
    for (const [name, [top, left]] of Object.entries(boxes))
      screen.getByRole("button", { name }).getBoundingClientRect = () =>
        ({ top, left, width: 180, height: 56, right: left + 180, bottom: top + 56 }) as DOMRect;
    press("ArrowDown");
    press("ArrowRight", focused() as Element);
    expect(focused()).toBe(screen.getByRole("button", { name: "Two" }));
    press("ArrowDown", focused() as Element);
    expect(focused()).toBe(screen.getByRole("button", { name: "Four" }));
    press("ArrowLeft", focused() as Element);
    expect(focused()).toBe(screen.getByRole("button", { name: "Three" }));
    press("ArrowUp", focused() as Element);
    expect(focused()).toBe(screen.getByRole("button", { name: "One" }));
  });
});

function LateRows({ ready }: { ready: boolean }) {
  const walk = useRovingList<HTMLDivElement>();
  return (
    <div ref={walk.ref} onKeyDown={walk.onKeyDown} onFocus={walk.onFocus}>
      {["One", "Two"].map((name) => (
        <button key={name} type="button" {...ROVING_ROW} disabled={!ready}>
          {name}
        </button>
      ))}
      <button type="button" {...ROVING_ROW}>
        Behind
      </button>
    </div>
  );
}

describe("the one Tab stop", () => {
  // Live 2026-11-10 What Atlas did's first rows were disabled until their links were read, so
  // the list's Tab stop stuck on its last row and Tab entered the list at its foot.
  it("is the first row once it can take focus, until the user has been in the list", async () => {
    const { rerender } = render(<LateRows ready={false} />);
    expect(screen.getByRole("button", { name: "Behind" })).toHaveAttribute("tabindex", "0");
    rerender(<LateRows ready />);
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.getByRole("button", { name: "One" })).toHaveAttribute("tabindex", "0");
    expect(screen.getByRole("button", { name: "Behind" })).toHaveAttribute("tabindex", "-1");
  });
});

function FieldOverRows() {
  const walk = useRovingList<HTMLDivElement>({ fromRest: true });
  return (
    <main>
      <SearchField value="" onValue={() => undefined} label="Find someone" placeholder="Find" />
      <div ref={walk.ref} onKeyDown={walk.onKeyDown} onFocus={walk.onFocus}>
        {["Elena", "Priya"].map((name) => (
          <button key={name} type="button" {...ROVING_ROW}>
            {name}
          </button>
        ))}
      </div>
    </main>
  );
}

describe("a page's search field (R54)", () => {
  it("ArrowDown in the field goes to the list's first row; ArrowUp on that row comes back", () => {
    render(<FieldOverRows />);
    const field = screen.getByLabelText("Find someone");
    field.focus();
    press("ArrowDown", field);
    expect(focused()).toBe(screen.getByRole("button", { name: "Elena" }));
    press("ArrowUp", screen.getByRole("button", { name: "Elena" }));
    expect(focused()).toBe(field);
  });
});

function DayFromRest({ dialog = false }: { dialog?: boolean }) {
  useFromRest(() => document.querySelector<HTMLElement>("[data-today]"));
  return (
    <>
      <button type="button" data-today="" tabIndex={-1}>
        Today
      </button>
      {dialog && <div role="dialog" aria-label="Search" />}
    </>
  );
}

describe("useFromRest (R54)", () => {
  it("ArrowDown from rest focuses the page's first place, and nothing while a dialog is open", () => {
    const { unmount } = render(<DayFromRest dialog />);
    press("ArrowDown");
    expect(focused()).toBe(document.body);
    unmount();
    render(<DayFromRest />);
    press("ArrowDown");
    expect(focused()).toBe(screen.getByRole("button", { name: "Today" }));
  });
});

// R195 (RULINGS-B1): from rest the first ArrowDown lands on the row where the arrows last were,
// never on the row after it, and on the first row when there is none.
describe("from rest, after the arrows were in the list (R195)", () => {
  it("arrows to the third row, focus dropped, ArrowDown: the third row", () => {
    render(<Rows />);
    press("ArrowDown");
    expect(focused()).toHaveTextContent("One");
    press("ArrowDown", focused() as Element);
    press("ArrowDown", focused() as Element);
    expect(focused()).toHaveTextContent("Three");
    act(() => (document.activeElement as HTMLElement).blur());
    expect(focused()).toBe(document.body);
    press("ArrowDown");
    expect(focused()).toHaveTextContent("Three");
    act(() => (document.activeElement as HTMLElement).blur());
    press("ArrowUp");
    expect(focused()).toHaveTextContent("Three");
  });
});

/** A list with a row, then an element that is not a row and holds three rows (a gallery's list,
 * focus resting on it after a pointer press), then a row after. */
function RowsAroundAHolder() {
  const walk = useRovingList<HTMLDivElement>();
  return (
    <div
      ref={walk.ref}
      onKeyDown={walk.onKeyDown}
      onFocus={walk.onFocus}
      tabIndex={-1}
      aria-label="Page"
    >
      <button type="button" {...ROVING_ROW}>
        Above
      </button>
      <ul tabIndex={-1} aria-label="Holder">
        {["In one", "In two", "In three"].map((name) => (
          <li key={name}>
            <button type="button" {...ROVING_ROW}>
              {name}
            </button>
          </li>
        ))}
      </ul>
      <button type="button" {...ROVING_ROW}>
        After
      </button>
    </div>
  );
}

// A walking key pressed on an element that holds rows is that element's own and lands inside it:
// Home on its first row, End on its last, an arrow on the list's stop when the stop is one of
// them, else on the first of them; the key's default prevented.
describe("a walking key on an element holding rows inside the list", () => {
  const button = (name: string) => screen.getByRole("button", { name });
  const holder = () => screen.getByRole("list", { name: "Holder" });

  it("Home on the holder lands on its first row", () => {
    render(<RowsAroundAHolder />);
    act(() => holder().focus());
    expect(press("Home", holder())).toBe(false);
    expect(focused()).toBe(button("In one"));
  });

  it("End on the holder lands on its last row", () => {
    render(<RowsAroundAHolder />);
    act(() => holder().focus());
    expect(press("End", holder())).toBe(false);
    expect(focused()).toBe(button("In three"));
  });

  it("ArrowDown on the holder, the list's stop on the row above it, lands on its first row", () => {
    render(<RowsAroundAHolder />);
    act(() => button("Above").focus());
    act(() => holder().focus());
    expect(press("ArrowDown", holder())).toBe(false);
    expect(focused()).toBe(button("In one"));
  });

  it("Home and End on the list itself land on the list's first and last row", () => {
    render(<RowsAroundAHolder />);
    const page = screen.getByLabelText("Page");
    act(() => page.focus());
    expect(press("Home", page)).toBe(false);
    expect(focused()).toBe(button("Above"));
    act(() => page.focus());
    expect(press("End", page)).toBe(false);
    expect(focused()).toBe(button("After"));
  });
});
