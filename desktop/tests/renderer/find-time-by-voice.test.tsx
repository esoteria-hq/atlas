// Find a time by voice (.scratch/compose-in-atlas/issues/07-find-a-time-by-voice.md): its say phrases
// said over Atlas's window do what clicking them does. Taking Atlas's pick, showing the next week and
// drafting the offer happen at once; a spoken "Send the invite" waits out Compose's 5-second
// phrase Undo where it shows, then sends as spoken (past ten guests the engine's floor puts it on
// its card instead); a click sends it at once, however many guests (the Undo after a press is
// retired: docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md).
import { act, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, statuses } from "./open-main-window";

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(new Date(2026, 9, 12, 8, 0));
});
afterEach(() => vi.useRealTimers());

/** Calendar's Find a time, open with these guests, as the rep adds them. */
async function findATime(...guests: string[]) {
  const engine = new FakeEngine();
  engine.calendar.accounts = [{ id: "rep", address: "rep@example.com", provider: "google" }];
  const page = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(page.user, "Calendar");
  await page.user.click(await screen.findByRole("button", { name: "New meeting" }));
  const find = within(await screen.findByRole("region", { name: "Find a time" }));
  // Pasted, not typed: each typed letter redraws the whole week.
  for (const guest of guests) {
    await page.user.click(find.getByRole("textbox", { name: "Guests" }));
    await page.user.paste(guest);
    await page.user.keyboard("{Enter}");
  }
  await find.findByText(/Atlas's pick: /);
  return { ...page, engine, find };
}

/** Five seconds and a little: a spoken change's Undo running out. */
const undoRunsOut = () => act(() => vi.advanceTimersByTimeAsync(5_100));

/** The invites the engine was asked to create, as asked. */
const creates = (engine: FakeEngine) =>
  engine.requests.filter((request) => request.method === "calendar.create").map((r) => r.params);

/** The free blocks picked, by name. */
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
  // The picks wear the dot light, as Atlas's pick does, never a black block (live 2026-10-22).
  const week = find.getByRole("group", { name: "Free times" });
  expect(week.querySelectorAll(".dotlight")).toHaveLength(2);
  expect(week.querySelector(".bg-ink")).toBeNull();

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
  expect(find.getByRole("button", { name: "Send the invite" })).toBeEnabled();
});

// Decision 2026-11-03 (.scratch/verification-2026-11-03/issues/16-big-sends-card.md): a send to
// more than ten people always gets a card, even when asked by voice.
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
  expect(screen.queryByRole("region", { name: "Find a time" })).toBeNull();
  // Eleven guests added one by one, each redrawing the week, take a while on a busy machine.
}, 15_000);

it("a click on “Send the invite” sends it at once, as pressed, with no Undo", async () => {
  const { find, user, engine } = await findATime("elena@contoso.com");
  await user.click(find.getByRole("button", { name: "Tue, Oct 13, 10 am to 10:30 am" }));

  await user.click(find.getByRole("button", { name: "Send the invite" }));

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
