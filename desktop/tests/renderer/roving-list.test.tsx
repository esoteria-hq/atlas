// A list the keyboard walks (components/use-roving-list.ts): one Tab stop, the arrows, Home and
// End, Return, and type-select.
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ROVING_ROW, useRovingList } from "../../src/renderer/components/use-roving-list";

function People({
  names,
  disabled = [],
  onOpen,
  onOpenRow,
}: {
  names: readonly string[];
  disabled?: readonly string[];
  onOpen?: (name: string) => void;
  onOpenRow?: (row: HTMLElement) => void;
}) {
  const rows = useRovingList<HTMLUListElement>({
    typeSelect: true,
    ...(onOpenRow && { onOpen: onOpenRow }),
  });
  return (
    <>
      <button type="button">Before</button>
      <ul ref={rows.ref} onKeyDown={rows.onKeyDown} onFocus={rows.onFocus}>
        {names.map((name) =>
          onOpenRow ? (
            <li key={name} {...ROVING_ROW} aria-label={name}>
              {name}
            </li>
          ) : (
            <li key={name}>
              <button
                type="button"
                {...ROVING_ROW}
                disabled={disabled.includes(name)}
                onClick={() => onOpen?.(name)}
              >
                {name}
              </button>
            </li>
          ),
        )}
      </ul>
      <button type="button">After</button>
    </>
  );
}

const NAMES = ["Ada Park", "Ben Ortiz", "Bea Lin", "Cy Rhodes"];
const row = (name: string) => screen.getByRole("button", { name });

describe("a list the keyboard walks", () => {
  it("is one Tab stop: Tab enters on a row and leaves past the rest", async () => {
    const user = userEvent.setup();
    render(<People names={NAMES} />);
    await user.click(screen.getByRole("button", { name: "Before" }));
    await user.tab();
    expect(row("Ada Park")).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("button", { name: "After" })).toHaveFocus();
  });

  it("moves with the arrows, Home and End, and Tab comes back to the row last on", async () => {
    const user = userEvent.setup();
    render(<People names={NAMES} />);
    row("Ada Park").focus();
    await user.keyboard("{ArrowDown}");
    expect(row("Ben Ortiz")).toHaveFocus();
    await user.keyboard("{ArrowDown}{ArrowDown}{ArrowDown}");
    expect(row("Cy Rhodes")).toHaveFocus();
    await user.keyboard("{ArrowUp}");
    expect(row("Bea Lin")).toHaveFocus();
    await user.keyboard("{Home}");
    expect(row("Ada Park")).toHaveFocus();
    await user.keyboard("{End}");
    expect(row("Cy Rhodes")).toHaveFocus();

    expect(row("Cy Rhodes")).toHaveAttribute("tabindex", "0");
    expect(row("Ada Park")).toHaveAttribute("tabindex", "-1");
    await user.tab({ shift: true });
    await user.tab();
    expect(row("Cy Rhodes")).toHaveFocus();
  });

  it("skips a row that can't be opened", async () => {
    const user = userEvent.setup();
    render(<People names={NAMES} disabled={["Ben Ortiz"]} />);
    row("Ada Park").focus();
    await user.keyboard("{ArrowDown}");
    expect(row("Bea Lin")).toHaveFocus();
  });

  it("Return opens a row that is a button, as a click does", async () => {
    const user = userEvent.setup();
    const onOpen = vi.fn();
    render(<People names={NAMES} onOpen={onOpen} />);
    row("Ada Park").focus();
    await user.keyboard("{ArrowDown}{Enter}");
    expect(onOpen).toHaveBeenCalledWith("Ben Ortiz");
  });

  it("Return on a row that isn't a button does only what the list says it does", () => {
    const onOpenRow = vi.fn();
    render(<People names={NAMES} onOpenRow={onOpenRow} />);
    const first = screen.getByLabelText("Bea Lin");
    first.focus();
    fireEvent.keyDown(first, { key: "Enter" });
    expect(onOpenRow).toHaveBeenCalledWith(first);
  });

  it("goes to a name by its first letters; the same letter again walks those names", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    const user = userEvent.setup();
    render(<People names={NAMES} />);
    row("Ada Park").focus();
    await user.keyboard("c");
    expect(row("Cy Rhodes")).toHaveFocus();
    // A pause starts a new search.
    vi.setSystemTime(Date.now() + 1000);
    await user.keyboard("b");
    expect(row("Ben Ortiz")).toHaveFocus();
    await user.keyboard("b");
    expect(row("Bea Lin")).toHaveFocus();
    vi.setSystemTime(Date.now() + 1000);
    // Letters typed together narrow to one name.
    await user.keyboard("ad");
    expect(row("Ada Park")).toHaveFocus();
  });

  it("leaves the keys of a field inside the list alone", () => {
    function WithField() {
      const rows = useRovingList<HTMLDivElement>();
      return (
        <div ref={rows.ref} onKeyDown={rows.onKeyDown} onFocus={rows.onFocus}>
          <button type="button" {...ROVING_ROW}>
            One
          </button>
          <input aria-label="Rename" />
          <button type="button" {...ROVING_ROW}>
            Two
          </button>
        </div>
      );
    }
    render(<WithField />);
    const field = screen.getByRole("textbox", { name: "Rename" });
    field.focus();
    expect(fireEvent.keyDown(field, { key: "ArrowDown" })).toBe(true);
    expect(field).toHaveFocus();
  });
});
