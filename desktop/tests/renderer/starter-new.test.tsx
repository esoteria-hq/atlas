// The search over all of an area's starters and the New mark a new one wears (FIX-SPEC-R6 S6):
// typing finds starters by title and sentence. Which starts are new is the engine's read
// (work-starts-read.test.tsx).
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import {
  filterStarters,
  NewMark,
  useStarterSearch,
} from "../../src/renderer/app/work/StarterSearch";

describe("finding a starter", () => {
  const STARTERS = [
    { id: "prospecting", title: "People to sell to", say: "Find me " },
    { id: "cold-outreach", title: "A first email to someone new", say: "Write a first email to " },
    {
      id: "battlecard",
      title: "A battlecard",
      say: "Make me a battlecard for when we go up against ",
    },
  ];

  it("filters by title and by the sentence", () => {
    expect(filterStarters(STARTERS, "email").map((one) => one.id)).toEqual(["cold-outreach"]);
    expect(filterStarters(STARTERS, "go up").map((one) => one.id)).toEqual(["battlecard"]);
    expect(filterStarters(STARTERS, "")).toHaveLength(3);
  });

  it("draws one search field whose words filter the list", async () => {
    function Harness() {
      const { search, shown } = useStarterSearch(STARTERS);
      return (
        <>
          {search}
          <ul>
            {shown.map((one) => (
              <li key={one.id}>{one.title}</li>
            ))}
          </ul>
        </>
      );
    }
    render(<Harness />);
    await userEvent.type(screen.getByRole("textbox", { name: "Find in what Atlas does" }), "sell");
    expect(screen.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      "People to sell to",
    ]);
  });

  it("prints New as text, in the third ink", () => {
    render(<NewMark />);
    expect(screen.getByText("New")).toHaveClass("text-faint", "text-ink-3");
  });
});
