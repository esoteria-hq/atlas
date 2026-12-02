// The New mark on a starter and the search over all of an area's starters (FIX-SPEC-R6 S6, Builder
// B's part): the first read marks nothing new; a starter listed later is new, first, until it is
// opened or 14 days pass; typing finds starters by title and sentence.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, renderHook, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import {
  isNewStarter,
  markOpened,
  NEW_FOR_MS,
  newFirst,
  noteListed,
  useStarterNew,
} from "../../src/renderer/app/work/starter-new";
import {
  filterStarters,
  NewMark,
  useStarterSearch,
} from "../../src/renderer/app/work/StarterSearch";

const DAY = 24 * 60 * 60 * 1000;
const T0 = Date.UTC(2026, 10, 1);

describe("which starters are new", () => {
  it("marks nothing new on a first ever read", () => {
    const set = noteListed(null, ["prospecting", "cold-outreach"], T0);
    expect(isNewStarter(set, "prospecting", T0)).toBe(false);
    expect(isNewStarter(set, "cold-outreach", T0 + DAY)).toBe(false);
  });

  it("marks nothing new while the set is under a minute old", () => {
    const first = noteListed(null, ["prospecting"], T0);
    const soon = noteListed(first, ["prospecting", "warm-outreach"], T0 + 30_000);
    expect(isNewStarter(soon, "warm-outreach", T0 + 30_000)).toBe(false);
  });

  it("marks one added later new, for 14 days, or until it is opened", () => {
    const first = noteListed(null, ["prospecting"], T0);
    const later = noteListed(first, ["prospecting", "battlecard"], T0 + DAY);
    expect(isNewStarter(later, "battlecard", T0 + DAY)).toBe(true);
    expect(isNewStarter(later, "prospecting", T0 + DAY)).toBe(false);
    expect(isNewStarter(later, "battlecard", T0 + DAY + NEW_FOR_MS)).toBe(false);
    expect(isNewStarter(markOpened(later, "battlecard"), "battlecard", T0 + 2 * DAY)).toBe(false);
  });

  it("takes the engine's added_at in place of the first listing", () => {
    expect(isNewStarter(null, "battlecard", T0 + DAY, T0)).toBe(true);
    expect(isNewStarter(null, "battlecard", T0 + 15 * DAY, T0)).toBe(false);
  });

  it("sorts new ones first, the rest as they were", () => {
    const listed = [{ id: "a" }, { id: "b" }, { id: "c" }];
    expect(newFirst(listed, (id) => id === "c").map((one) => one.id)).toEqual(["c", "a", "b"]);
  });

  it("keeps the set with the page copy as starters are listed", async () => {
    const client = new QueryClient();
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
    const first = renderHook(({ ids }) => useStarterNew(ids, Date.now()), {
      wrapper,
      initialProps: { ids: ["prospecting"] },
    });
    await waitFor(() => expect(client.getQueryData(["starters-seen"])).not.toBeUndefined());
    expect(first.result.current.isNew("prospecting")).toBe(false);
    const query = client.getQueryCache().find({ queryKey: ["starters-seen"] });
    expect(query?.meta?.kept).toBe(true);
  });
});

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
