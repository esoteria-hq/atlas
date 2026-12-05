// The list view (FIX-SPEC-AREAS 6, A-R13, A-R14), from its typed fixture until areas ask 4 (V66):
// its head and waiting card, how full each column Atlas fills is, the sources it tried in order, the
// column being filled, the signals, and no key that buys, sends or writes to a CRM.
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { ListView } from "../../src/renderer/app/work/board";
import { triedWords } from "../../src/renderer/app/work/board/board-words";
import { LIST_FIXTURE, LIST_SOURCES } from "../../src/renderer/app/work/board/list-fixture";
import { draw, must } from "./board-fixtures";

const NOW = (LIST_FIXTURE.updated_at + 3_600) * 1000;

function drawView(onWaiting: (id: string) => void = () => {}) {
  return draw(
    <ListView list={LIST_FIXTURE} sources={LIST_SOURCES} now={NOW} onWaiting={onWaiting} />,
  );
}

describe("the list view", () => {
  it("says its name, its rows and that a card waits, whose words open it", async () => {
    const user = userEvent.setup();
    const opened: string[] = [];
    drawView((id) => opened.push(id));
    expect(screen.getByRole("heading", { name: "RevOps heads, Series B" })).toBeVisible();
    expect(screen.getByText("40 rows")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Waiting on your yes" }));
    expect(opened).toEqual(["card-fill-phones"]);
  });

  it("says how full each column Atlas fills is, and the sources it tried, in order", async () => {
    const user = userEvent.setup();
    const { container } = drawView();
    const email = must(container.querySelector<HTMLElement>("[data-column=email]"));
    expect(email).toHaveTextContent("38 of 40 filled");
    expect(email).toHaveAccessibleDescription("Tried Apollo, then Hunter");
    await user.hover(email);
    expect(within(email).getByText("Tried Apollo, then Hunter")).toBeVisible();
    expect(triedWords(["Apollo"])).toBe("Tried Apollo");
  });

  it("marks the one column being filled with a plum line, never a light", () => {
    const { container } = drawView();
    const phone = must(container.querySelector("[data-column=phone]"));
    expect(phone).toHaveTextContent("Filling in");
    expect(phone).toHaveAttribute("data-working");
    expect(phone).toHaveClass("shadow-[inset_0_-2px_0_var(--color-work)]");
    expect(container.querySelectorAll("[data-working]")).toHaveLength(1);
    expect(container.querySelectorAll(".dotlight")).toHaveLength(0);
  });

  it("shows each row's signal with its age", () => {
    const { container } = drawView();
    const signals = [...container.querySelectorAll("[data-signal]")].map((s) => s.textContent);
    expect(signals).toHaveLength(2);
    expect(signals[0]).toMatch(/^Posted two RevOps roles this week /);
  });

  it("has no key that buys, sends or writes to a CRM", () => {
    drawView();
    const keys = screen.getAllByRole("button").map((b) => b.textContent ?? "");
    expect(keys).toEqual(["Waiting on your yes"]);
    for (const word of [/buy/i, /send/i, /crm/i, /enrich/i, /waterfall/i, /clay/i])
      expect(document.body.textContent).not.toMatch(word);
  });
});
