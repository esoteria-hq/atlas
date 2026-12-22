// The fields a form asks a day and a time with, inside the window that asks: typed or picked, by
// hand or by keyboard, and one Escape closes the list, not the window.
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Modal } from "../../src/renderer/components/modal";
import {
  AlertDialog,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
} from "../../src/renderer/components/ui/dialog";
import { DateField } from "../../src/renderer/components/ui/date-field";
import { TimeField } from "../../src/renderer/components/ui/time-field";

beforeEach(() => vi.useFakeTimers({ now: new Date(2026, 11, 22, 9), shouldAdvanceTime: true }));
afterEach(() => vi.useRealTimers());

function Form({ onClose = () => undefined, min }: { onClose?: () => void; min?: string }) {
  const [day, setDay] = useState("2026-12-22");
  const [from, setFrom] = useState("09:00");
  const [to, setTo] = useState("09:30");
  const [any, setAny] = useState("08:00");
  return (
    <Modal title="A form" onClose={onClose}>
      <DateField aria-label="Day" value={day} min={min} onChange={setDay} />
      <TimeField aria-label="Starts" value={from} onChange={setFrom} />
      <TimeField aria-label="Ends" value={to} after={from} onChange={setTo} />
      <TimeField aria-label="From" value={any} empty="Any time" onChange={setAny} />
      <output>{[day, from, to, any || "any"].join(" ")}</output>
    </Modal>
  );
}
const open = (props: Parameters<typeof Form>[0] = {}) => {
  render(<Form {...props} />);
  return userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
};
const kept = () => screen.getByRole("status", { hidden: true }).textContent;
const time = (name: string) => screen.getByRole("combobox", { name });

describe("a day", () => {
  it("is picked from its month, by hand and across a year's end", async () => {
    const user = open();
    await user.click(screen.getByRole("button", { name: "Day, Tue, Dec 22" }));
    await user.click(screen.getByRole("button", { name: "Later month" }));
    await user.click(screen.getByRole("button", { name: "Friday, January 1" }));
    expect(kept()).toContain("2027-01-01");
    expect(screen.getByRole("button", { name: "Day, Fri, Jan 1, 2027" })).toHaveFocus();
  });

  it("is picked by the arrows, and never before the first day allowed", async () => {
    const user = open({ min: "2026-12-22" });
    await user.click(screen.getByRole("button", { name: /^Day/ }));
    expect(screen.getByRole("button", { name: "Tuesday, December 22" })).toHaveFocus();
    expect(screen.getByRole("button", { name: "Monday, December 21" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Earlier month" })).toBeDisabled();
    await user.keyboard("{ArrowUp}");
    await user.keyboard("{ArrowRight}{ArrowRight}");
    await user.keyboard("{Enter}");
    expect(kept()).toContain("2026-12-24");
  });
});

describe("a time", () => {
  it("is typed as it is said, and kept when the user leaves the field", async () => {
    const user = open();
    await user.clear(time("Starts"));
    await user.type(time("Starts"), "2:15");
    await user.tab();
    expect(time("Starts")).toHaveValue("2:15 pm");
    expect(kept()).toContain("14:15");
  });

  it("puts back the time that was there when the words are no time", async () => {
    const user = open();
    await user.clear(time("Starts"));
    await user.type(time("Starts"), "soon");
    await user.tab();
    expect(time("Starts")).toHaveValue("9 am");
  });

  it("is picked from a list that says how long each end makes it", async () => {
    const user = open();
    await user.click(time("Ends"));
    const list = within(screen.getByRole("listbox", { name: "Times" }));
    expect(list.getAllByRole("option")[0]).toHaveTextContent("9:30 am30 min");
    await user.click(list.getByRole("option", { name: /^10:30 am/ }));
    expect(time("Ends")).toHaveValue("10:30 am");
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("is picked by the arrows and Return", async () => {
    const user = open();
    await user.click(time("Ends"));
    await user.keyboard("{ArrowDown}{ArrowDown}{Enter}");
    expect(kept()).toContain("10:30");
  });

  it("may be none where that means something, and nowhere else", async () => {
    const user = open();
    await user.clear(time("From"));
    await user.tab();
    expect(kept()).toContain("any");
    await user.clear(time("Starts"));
    await user.tab();
    expect(time("Starts")).toHaveValue("9 am");
  });
});

it("Escape puts back the time that was there, and leaving the field keeps it", async () => {
  const user = open();
  await user.clear(time("Starts"));
  await user.type(time("Starts"), "11pm");
  await user.keyboard("{Escape}");
  await user.tab();
  expect(time("Starts")).toHaveValue("9 am");
});

it("a question asked from a window is over it, where it can be seen and answered", () => {
  render(
    <>
      <Modal title="About Maya" onClose={() => undefined}>
        Who they are
      </Modal>
      <AlertDialog open>
        <AlertDialogContent>
          <AlertDialogTitle>Delete Maya?</AlertDialogTitle>
          <AlertDialogDescription>This removes them.</AlertDialogDescription>
        </AlertDialogContent>
      </AlertDialog>
    </>,
  );
  const layer = (element: Element) => Number(/(?:^| )z-(\d+)/.exec(element.className)?.[1]);
  const windowLayer = layer(screen.getByRole("dialog", { hidden: true }));
  const asked = screen.getByRole("alertdialog", { hidden: true });
  expect(layer(asked)).toBeGreaterThan(windowLayer);
  expect(layer(asked.previousElementSibling as Element)).toBeGreaterThan(windowLayer);
});

it("one Escape closes the open list or month, and the next the window", async () => {
  const onClose = vi.fn();
  const user = open({ onClose });
  await user.click(time("Starts"));
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("listbox")).toBeNull();
  expect(onClose).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: /^Day/ }));
  await user.keyboard("{Escape}");
  expect(onClose).not.toHaveBeenCalled();
  await user.keyboard("{Escape}");
  expect(onClose).toHaveBeenCalledTimes(1);
});
