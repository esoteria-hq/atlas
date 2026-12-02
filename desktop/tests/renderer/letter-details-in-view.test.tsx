// R141 for letters (N3, checkpoint 21): Details opening in a card group's open letter brings that
// letter into view, its keys clear of the pane's foot, never the whole group: a group taller than
// the window keeps its top in view, which left the letter's Details and Send 82 px below the
// window's foot at 840x560. A card's own Details still brings its Needs you row (R141 as built).
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it } from "vitest";
import { CardDetails } from "../../src/renderer/components/card-frame";
import { brought } from "../../src/renderer/lib/scroll-into-view";

afterEach(() => {
  brought.watch = null;
});

/** What Details asked to bring into view, smoothly, once pressed. */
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
