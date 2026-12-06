// Details opening in a card group's open letter brings that letter into view, never the whole
// group.
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it } from "vitest";
import { CardDetails } from "../../src/renderer/components/card-frame";
import { brought } from "../../src/renderer/lib/scroll-into-view";

afterEach(() => {
  brought.watch = null;
});

async function broughtOnDetails(): Promise<HTMLElement[]> {
  const asked: HTMLElement[] = [];
  brought.watch = (element, smooth) => {
    if (smooth) asked.push(element);
  };
  await userEvent.setup().click(screen.getByRole("button", { name: "Details" }));
  await waitFor(() => expect(asked.length).toBeGreaterThan(0));
  return asked;
}

it("brings a group's open letter into view, not the group", async () => {
  render(
    <main>
      <div data-need="group">
        <ul>
          <li data-letter="">
            <button type="button">Email to sam@globex.com Close</button>
            <div data-card="card-sam" data-testid="letter">
              <CardDetails>Worked out</CardDetails>
              <button type="button">Send</button>
            </div>
          </li>
        </ul>
        <button type="button">Send all 3</button>
      </div>
    </main>,
  );
  const asked = await broughtOnDetails();
  for (const element of asked) expect(element).toBe(screen.getByTestId("letter"));
});

it("still brings a card's own Needs you row into view", async () => {
  render(
    <main>
      <div data-need="card" data-testid="row">
        <div data-card="card-invite">
          <CardDetails>Worked out</CardDetails>
          <button type="button">Send</button>
        </div>
      </div>
    </main>,
  );
  const asked = await broughtOnDetails();
  for (const element of asked) expect(element).toBe(screen.getByTestId("row"));
});
