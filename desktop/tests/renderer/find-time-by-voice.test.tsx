// Find a time by voice: its say phrases said over Atlas's window do what clicking them does.
// A click sends at once, with no Undo
// (docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md).
import { screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, statuses, undoRunsOut } from "./open-main-window";

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(new Date(2026, 9, 12, 8, 0));
});
afterEach(() => vi.useRealTimers());

async function findATime(...guests: string[]) {
  const engine = new FakeEngine();
  engine.calendar.accounts = [{ id: "rep", address: "rep@example.com", provider: "google" }];
  const page = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(page.user, "Calendar");
  await page.user.click(await screen.findByRole("button", { name: "New meeting" }));
  const find = within(await screen.findByRole("dialog", { name: "Find a time" }));
  // The fake clock moves in 20 ms steps, so a pause between keys would wait a step each.
  const typist = page.user.setup({ delay: null });
  for (const guest of guests) {
    await typist.type(find.getByRole("textbox", { name: "Guests" }), `${guest}{Enter}`);
  }
  await find.findByText(/Atlas's pick: /);
  return { ...page, engine, find };
}

const creates = (engine: FakeEngine) =>
  engine.requests.filter((request) => request.method === "calendar.create").map((r) => r.params);

const picked = (find: ReturnType<typeof within>) =>
  within(find.getByRole("group", { name: "Free times" }))
    .queryAllByRole("button", { pressed: true })
    .map((block) => block.getAttribute("aria-label"));

it("says its phrases in the one hint grammar: Hold, the keys, and say", async () => {
  const { find } = await findATime("elena@contoso.com");

  const hints = find.getAllByText(/^and say$/).map((join) => join.closest("p") as HTMLElement);
  expect(hints.length).toBeGreaterThan(0);
  for (const hint of hints) expect(hint).toHaveTextContent(/^Hold\s*⌥\s*Space\s*and say\s*“/);
});

it("“Take Atlas's pick” picks it at once", async () => {
  const { say, find } = await findATime("elena@contoso.com");

  expect(await say("take Atlas's pick")).toMatchObject({
    kind: "acted",
    notice: "Taking Atlas's pick.",
  });
  expect(picked(find)).toEqual(["Tue, Oct 13, 10 am to 10:30 am"]);
});

it("“Show next week” shows it at once", async () => {
  const { say, find } = await findATime("elena@contoso.com");

  expect(await say("show next week")).toMatchObject({
    kind: "acted",
    notice: "Showing next week.",
  });
  expect(find.getByRole("button", { name: "Earlier week" })).toBeEnabled();
  expect(find.getByRole("button", { name: "Mon, Oct 19, 9 am to 9:30 am" })).toBeInTheDocument();
});

it("“Offer these times” drafts the offer at once, and it waits on Approvals", async () => {
  const { say, find, user, engine } = await findATime("elena@contoso.com");
  await user.click(find.getByRole("button", { name: "Tue, Oct 13, 10 am to 10:30 am" }));
  await user.click(find.getByRole("button", { name: "Tue, Oct 13, 2 pm to 2:30 pm" }));
  const week = find.getByRole("group", { name: "Free times" });
  expect(week.querySelectorAll(".dotlight")).toHaveLength(2);
  expect(week.querySelectorAll(".dotlight > .bg-ink")).toHaveLength(2);

  expect(await say("offer these times")).toMatchObject({
    kind: "acted",
    notice: "Drafting the offer. It waits in Needs you.",
  });
  expect(
    await screen.findByText(
      "Atlas drafted the email offering elena those times. It waits in Needs you for your yes.",
    ),
  ).toBeInTheDocument();
  const offer = engine.requests.find((request) => request.method === "calendar.offer");
  expect(offer?.params).toMatchObject({ guests: ["elena@contoso.com"], duration_minutes: 30 });
  expect(engine.cards.size).toBe(1);
});

it("“Send the invite” waits out one Undo where it shows, then sends it as spoken", async () => {
  const { say, find, user, engine } = await findATime("elena@contoso.com");
  await user.click(find.getByRole("button", { name: "Tue, Oct 13, 10 am to 10:30 am" }));

  expect(await say("send the invite")).toMatchObject({
    kind: "acted",
    notice: "Sending the invite in 5 seconds. Undo is on the page.",
  });
  expect(statuses().filter((status) => status?.includes("Sending the invite"))).toEqual([
    "Heard “send the invite”. Sending the invite in 5 sUndo",
  ]);
  expect(creates(engine)).toEqual([]);

  await undoRunsOut();
  expect(await screen.findByRole("heading", { name: "Call with elena" })).toBeInTheDocument();
  expect(creates(engine)).toEqual([
    expect.objectContaining({ by: "spoken", attendees: ["elena@contoso.com"] }),
  ]);
});

it("Undo on a spoken “Send the invite” sends nothing", async () => {
  const { say, find, user, engine } = await findATime("elena@contoso.com");
  await user.click(find.getByRole("button", { name: "Tue, Oct 13, 10 am to 10:30 am" }));
  await say("send the invite");

  await user.click(find.getByRole("button", { name: "Undo" }));
  await undoRunsOut();

  expect(creates(engine)).toEqual([]);
  expect(find.getByRole("button", { name: "Send the invite, Tue 10 am" })).toBeEnabled();
});

it("with more than ten guests, a spoken “Send the invite” waits on its card in Needs you", async () => {
  const eleven = Array.from({ length: 11 }, (_, n) => `guest${n}@acme.com`);
  const { say, find, user, engine } = await findATime(...eleven);
  await user.click(find.getByRole("button", { name: "Tue, Oct 13, 10 am to 10:30 am" }));

  await say("send the invite");
  await undoRunsOut();

  expect(
    await screen.findByText(
      "The invite reaches 11 people, so it waits on its card in Needs you for your yes.",
    ),
  ).toBeInTheDocument();
  expect(creates(engine)).toEqual([expect.objectContaining({ by: "spoken", attendees: eleven })]);
  expect([...engine.cards.values()].map((card) => card.kind)).toEqual(["calendar.change"]);
  expect(screen.queryByRole("dialog", { name: "Find a time" })).toBeNull();
}, 15_000);

it("a click on “Send the invite” sends it at once, as pressed, with no Undo", async () => {
  const { find, user, engine } = await findATime("elena@contoso.com");
  await user.click(find.getByRole("button", { name: "Tue, Oct 13, 10 am to 10:30 am" }));

  await user.click(find.getByRole("button", { name: "Send the invite, Tue 10 am" }));

  await screen.findByRole("heading", { name: "Call with elena" });
  expect(statuses().filter((status) => status?.includes("Sending the invite in"))).toEqual([]);
  expect(creates(engine)).toEqual([
    expect.objectContaining({ by: "pressed", attendees: ["elena@contoso.com"] }),
  ]);
});

it("“send it” reaches “Send the invite” through the reader, and waits out its Undo", async () => {
  const { say, find, user, engine } = await findATime("elena@contoso.com");
  await user.click(find.getByRole("button", { name: "Tue, Oct 13, 10 am to 10:30 am" }));
  engine.reader.fits("send it", "Send the invite");

  expect(await say("send it")).toMatchObject({
    kind: "acted",
    notice: "Sending the invite in 5 seconds. Undo is on the page.",
  });
  expect(engine.reader.sent[0]?.phrases).toContainEqual(
    expect.objectContaining({ words: "Send the invite", sends: true }),
  );
  expect(engine.reader.sent[0]?.card_lit).toBe(false);

  await undoRunsOut();
  await screen.findByRole("heading", { name: "Call with elena" });
  expect(creates(engine)).toEqual([expect.objectContaining({ by: "spoken" })]);
});

it("with someone on it, the foot's key sends Atlas's own pick; with no one, it waits for a guest", async () => {
  const { find, user, engine } = await findATime();
  expect(await find.findByRole("button", { name: "Send the invite, Tue 10 am" })).toBeDisabled();

  await user.type(find.getByRole("textbox", { name: "Guests" }), "elena@contoso.com{Enter}");
  const send = await find.findByRole("button", { name: /^Send the invite, / });
  expect(send).toHaveAttribute("data-variant", "primary");
  await user.click(send);

  await screen.findByRole("heading", { name: "Call with elena" });
  expect(creates(engine)).toEqual([
    expect.objectContaining({
      by: "pressed",
      attendees: ["elena@contoso.com"],
      start: new Date(2026, 9, 13, 10).toISOString(),
    }),
  ]);
});
