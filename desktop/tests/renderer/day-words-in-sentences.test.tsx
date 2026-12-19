// A day said near today inside a sentence is lowercase ("closes today", "due today"); standing
// alone, as a column's or a fact's value, it keeps its capital.
import { screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import { InlineHandles } from "../../src/renderer/app/person/PageFacts";
import { PageRail } from "../../src/renderer/app/person/PageRail";
import { draw, fakeSources, NOW, page } from "./board-fixtures";
import { pageOf } from "./fake-rolodex-pages";

it("says a deal closing today in lowercase in the inline header summary", () => {
  const deal = page("deals/acme-pilot.md", {
    kind: "deal",
    deal: { stage: "negotiating", amount: null, currency: "USD", close: "2026-11-13" },
  } as never);
  const { container } = draw(<InlineHandles page={pageOf(deal)} now={NOW} />);
  expect(container).toHaveTextContent("Negotiating · closes today");
});

it("says when a step is due on the user's own calendar, not this computer's", async () => {
  // Nov 13 3 pm UTC on this computer's clock is already Nov 14 in Auckland.
  const owes = [
    { who: "user" as const, what: "Send the pilot plan", due: "2026-11-14", lapsed: false },
  ];
  const entry = page("people/maya-ito.md", { tab: "clients" });
  const { sources } = fakeSources();
  const zoned = Object.assign(Object.create(sources), {
    timeZone: async () => ({ name: "Pacific/Auckland", from: null }),
  });
  draw(
    <PageRail
      page={pageOf(entry, { owes })}
      short="Maya"
      now={NOW}
      showOwes
      onOpen={() => {}}
      onIntro={() => {}}
    />,
    { sources: zoned },
  );
  await waitFor(() =>
    expect(screen.getByRole("region", { name: "Who owes what" })).toHaveTextContent(
      "You: Send the pilot plan, due today",
    ),
  );
});
