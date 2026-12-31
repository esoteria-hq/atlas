// A double click whose first press closes a window presses nothing behind it with the second.
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it } from "vitest";
import { useSecondPress } from "../../src/renderer/lib/second-press";

function Page({ stop }: { stop: () => void }) {
  useSecondPress();
  const [open, setOpen] = useState(true);
  return (
    <>
      <button type="button" onClick={stop}>
        Stop this task
      </button>
      {open && (
        <div role="dialog">
          <button type="button" onClick={() => setOpen(false)}>
            Send 5
          </button>
          <button type="button" onClick={stop}>
            Count
          </button>
        </div>
      )}
    </>
  );
}
const press = (name: string, detail: number) =>
  fireEvent.click(screen.getByRole("button", { name }), { detail });

it("keeps the second press of a pair from what stood behind the window", () => {
  let stopped = 0;
  render(<Page stop={() => (stopped += 1)} />);
  press("Send 5", 1);
  press("Stop this task", 2);
  expect(stopped).toBe(0);
  press("Stop this task", 1);
  expect(stopped).toBe(1);
});

it("leaves a double click inside an open window alone", () => {
  let counted = 0;
  render(<Page stop={() => (counted += 1)} />);
  press("Count", 1);
  press("Count", 2);
  expect(counted).toBe(2);
});
