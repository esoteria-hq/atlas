// A day said near today inside a sentence is lowercase ("closes today", "due today"); standing
// alone, as a column's or a fact's value, it keeps its capital.
import { screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { Now, waitsOf } from "../../src/renderer/app/person/Now";
import { Known } from "../../src/renderer/app/person/Known";
import { draw, NOW, page } from "./board-fixtures";
import { pageOf } from "./fake-rolodex-pages";

const NOTHING = () => {};

it("says a deal closing today in lowercase, inside its sentence", () => {
  const deal = {
    name: "Acme pilot",
    stage: "negotiating",
    crm_stage: null,
    amount: null,
    currency: "USD",
    close: "2026-11-13",
    people: [],
    page: null,
  };
  const { container } = draw(
    <Known
      page={pageOf(page("deals/acme-pilot.md", { kind: "deal", deal }))}
      short="Acme pilot"
      sections={[]}
      deals={[deal]}
      owes={false}
      dayStart={NOW}
      zone={undefined}
      follow={() => null}
      onOpen={NOTHING}
      onIntro={NOTHING}
      onFix={NOTHING}
      onSource={NOTHING}
    />,
  );
  expect(container).toHaveTextContent("Closes today");
});

it("says when a step is due on the user's own calendar, not this computer's", () => {
  // Nov 13 3 pm UTC on this computer's clock is already Nov 14 in Auckland.
  const owes = [
    { who: "user" as const, what: "Send the pilot plan", due: "2026-11-14", lapsed: false },
  ];
  const facts = {
    page: pageOf(page("people/ola-berg.md"), { owes }),
    drafts: [],
    meeting: null,
    reminder: null,
    now: NOW,
    dayStart: NOW,
    zone: "Pacific/Auckland",
    underWay: () => false,
  };
  const moves = {
    review: NOTHING,
    openMeeting: NOTHING,
    cancelReminder: NOTHING,
    doIt: NOTHING,
    reply: NOTHING,
    light: NOTHING,
  };
  draw(<Now facts={facts} waits={waitsOf(facts)} moves={moves} />);
  expect(screen.getByRole("region", { name: "Now" })).toHaveTextContent(
    "Send the pilot plan, you owe thisDue today",
  );
});
