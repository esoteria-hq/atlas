// A day said near today inside a sentence is lowercase ("Last in touch yesterday", "closes
// today"), as Still open's "Was due yesterday" is; standing alone, as a column's or a fact's value,
// it keeps its capital.
import { screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { FactsBar } from "../../src/renderer/app/person/PageFacts";
import { pageLine } from "../../src/renderer/app/person/page-line";
import { draw, NOW, page } from "./board-fixtures";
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
