// A day said near today inside a sentence is lowercase ("Last in touch yesterday", "closes
// today"), as Still open's "Was due yesterday" is; standing alone, as a column's or a fact's value,
// it keeps its capital.
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { FactsBar } from "../../src/renderer/app/person/PageFacts";
import { pageLine } from "../../src/renderer/app/person/page-line";
import { draw, fakeSources, NOW, page } from "./board-fixtures";
import { pageOf } from "./fake-rolodex-pages";

const MOVES = { cancelReminder: () => {}, doIt: () => {}, openMeeting: () => {} };

it("says the last touch yesterday in lowercase", () => {
  const entry = page("people/maya-ito.md", { last_touch: "2026-11-12", tab: "clients" });
  const line = pageLine(
    {
      page: pageOf(entry),
      short: "Maya",
      reminder: null,
      meeting: null,
      now: NOW,
      zone: undefined,
    },
    MOVES,
  );
  expect(line.text).toBe("Last in touch yesterday.");
});

it("says the last touch on the user's own calendar, not this computer's", () => {
  // Nov 13 3 pm UTC on this computer's clock is Nov 14 in Auckland: Nov 12 is two days back there.
  const entry = page("people/maya-ito.md", { last_touch: "2026-11-12", tab: "clients" });
  const line = pageLine(
    {
      page: pageOf(entry),
      short: "Maya",
      reminder: null,
      meeting: null,
      now: NOW,
      zone: "Pacific/Auckland",
    },
    MOVES,
  );
  expect(line.text).toBe("Last in touch Nov 12.");
});

it("says a deal closing today, and a page updated yesterday, in lowercase", () => {
  const deal = page("deals/acme-pilot.md", {
    kind: "deal",
    deal: { stage: "negotiating", amount: null, currency: "USD", close: "2026-11-13" },
  } as never);
  draw(<FactsBar page={pageOf(deal)} now={NOW} onOpen={() => {}} />);
  expect(screen.getByRole("region", { name: "On this page" })).toHaveTextContent("closes today");

  const plain = page("people/sam-wu.md", { updated: "2026-11-12" });
  draw(<FactsBar page={pageOf(plain)} now={NOW} onOpen={() => {}} />);
  expect(screen.getAllByRole("region", { name: "On this page" })[1]).toHaveTextContent(
    "Page updated yesterday",
  );
});

it("says when a step is due on the user's own calendar, not this computer's", async () => {
  // Nov 13 3 pm UTC on this computer's clock is already Nov 14 in Auckland.
  const owes = [
    { who: "user" as const, what: "Send the pilot plan", due: "2026-11-14", lapsed: false },
  ];
  const entry = page("people/maya-ito.md", { tab: "clients" });
  const line = pageLine(
    {
      page: pageOf(entry, { owes }),
      short: "Maya",
      reminder: null,
      meeting: null,
      now: NOW,
      zone: "Pacific/Auckland",
    },
    MOVES,
  );
  const { container } = draw(<p>{line.text}</p>);
  expect(container).toHaveTextContent("Next: Send the pilot plan, due today.");

  const { sources } = fakeSources();
  const zoned = Object.assign(Object.create(sources), {
    timeZone: async () => ({ name: "Pacific/Auckland", from: null }),
  });
  const user = userEvent.setup();
  draw(<FactsBar page={pageOf(entry, { owes })} now={NOW} onOpen={() => {}} />, {
    sources: zoned,
  });
  await user.click(screen.getByRole("button", { name: /On this page/ }));
  await waitFor(() =>
    expect(screen.getByRole("region", { name: "Who owes what" })).toHaveTextContent(
      "You: Send the pilot plan, due today",
    ),
  );
});
