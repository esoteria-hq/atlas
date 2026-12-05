// A walking key pressed on a list, or on a key aimed at it, lands on the list's stop and the page
// stays put.
import { act, fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { ROVING_ROW, useRovingList } from "../../src/renderer/components/use-roving-list";

const STARTS = ["People to sell to", "A first email", "A note to someone you know"];

const Rows = () =>
  STARTS.map((name) => (
    <li key={name}>
      <button type="button" {...ROVING_ROW}>
        {name}
      </button>
    </li>
  ));

function OwnList() {
  const rows = useRovingList<HTMLUListElement>();
  return (
    <ul
      aria-label="What Atlas does here"
      tabIndex={-1}
      ref={rows.ref}
      onKeyDown={rows.onKeyDown}
      onFocus={rows.onFocus}
    >
      <Rows />
    </ul>
  );
}

function InnerList() {
  const rows = useRovingList<HTMLDivElement>();
  return (
    <div ref={rows.ref} onKeyDown={rows.onKeyDown} onFocus={rows.onFocus}>
      <ul aria-label="What Atlas does here" tabIndex={-1}>
        <Rows />
      </ul>
    </div>
  );
}

const key = (name: string) => screen.getByRole("button", { name });
const list = () => screen.getByRole("list", { name: "What Atlas does here" });

function press(walk: string) {
  act(() => list().focus());
  const prevented = !fireEvent.keyDown(list(), { key: walk });
  return { prevented, at: document.activeElement };
}

it.each([
  ["on the list itself", OwnList],
  ["on the keys' list inside the hook's element", InnerList],
])(
  "%s: every walking key lands on the stop, End on the last, and the page does not move",
  (_, List) => {
    render(<List />);
    for (const walk of ["ArrowDown", "ArrowRight", "ArrowUp", "ArrowLeft", "Home"]) {
      expect(press(walk)).toEqual({ prevented: true, at: key("People to sell to") });
    }
    expect(press("End")).toEqual({ prevented: true, at: key("A note to someone you know") });
    act(() => key("A first email").focus());
    expect(press("ArrowDown")).toEqual({ prevented: true, at: key("A first email") });
    expect(press("Home")).toEqual({ prevented: true, at: key("People to sell to") });
  },
);

it("Return and p on the list still do nothing", () => {
  render(<OwnList />);
  for (const other of ["Enter", "p"]) {
    expect(press(other)).toEqual({ prevented: false, at: list() });
  }
});
