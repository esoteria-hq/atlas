// Coming up on Routines and the summary line's "next is": what Atlas says runs in the user's next
// seven days (`routine.upcoming`), by day, Atlas's own included and each pre-meeting brief named by
// its meeting; and a calendar Atlas couldn't read said quietly rather than a week with no briefs.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Upcoming } from "../../src/renderer/api/routines";
import { FakeRoutines } from "./fake-routines";
import { BUILT_INS, COLD, MARKET, NOW, at, openRoutines, routine } from "./routines-world";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

const run = (key: string, name: string, at: string) => ({ key, name, at });

/** Friday 9:30 am: Saturday's brief before the Acme renewal, Monday's market read and morning
 * brief, and Tuesday's brief before the team sync. */
const WEEK: Upcoming = {
  days: [
    { date: "2026-10-10", runs: [run("pre acme", "Brief: Acme renewal", at(10, 14, 30))] },
    {
      date: "2026-10-12",
      runs: [
        run("market", "Monday market read", at(12, 7)),
        run("morning", "Morning brief", at(12, 7, 30)),
      ],
    },
    { date: "2026-10-13", runs: [run("pre sync", "Brief: Team sync", at(13, 15, 30))] },
  ],
  calendarUnread: false,
  next: { name: "Monday market read", at: at(12, 7) },
};

const daysOf = (coming: HTMLElement) =>
  within(coming)
    .getAllByRole("listitem")
    .filter((item) => item.parentElement?.tagName === "OL");

it("Coming up lists what Atlas says runs in the next seven days, by day, each pre-meeting brief by its meeting", async () => {
  const routines = new FakeRoutines([MARKET, COLD, ...BUILT_INS]);
  routines.upcoming = WEEK;
  await openRoutines(routines);
  const coming = await screen.findByRole("region", { name: "Coming up" });
  const days = daysOf(coming);
  expect(days.map((day) => day.firstElementChild?.textContent)).toEqual(["Tomorrow", "Mon", "Tue"]);
  expect(days[0]).toHaveTextContent("2:30 pmBrief: Acme renewal");
  expect(days[1]).toHaveTextContent("7:00 amMonday market read7:30 amMorning brief");
  expect(within(coming).getByText("4 runs")).toBeVisible();
  expect(routines.upcomingAsked).toEqual([7]);
});

it("the summary line's next is the first of the user's own runs Atlas lists", async () => {
  const routines = new FakeRoutines([MARKET, COLD, ...BUILT_INS]);
  routines.upcoming = { ...WEEK, next: { name: "Deals gone cold", at: at(9, 16) } };
  await openRoutines(routines);
  expect(
    await screen.findByText("1 of your routines running · next is Deals gone cold, today 4:00 pm"),
  ).toBeVisible();
});

it("the summary line's next is the soonest routine's own next run when none of the user's comes within the week", async () => {
  const close = routine({ id: "own-close", name: "Month-end close", next: at(31, 9) });
  const routines = new FakeRoutines([close, ...BUILT_INS]);
  routines.upcoming = { days: [], calendarUnread: false, next: null };
  await openRoutines(routines);
  expect(
    await screen.findByText(
      "1 of your routines running · next is Month-end close, Oct 31, 9:00 am",
    ),
  ).toBeVisible();
});

it("a calendar Atlas couldn't read is said quietly in Coming up, not a week without briefs", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS]);
  routines.upcoming = { days: [], calendarUnread: true, next: null };
  await openRoutines(routines);
  const coming = await screen.findByRole("region", { name: "Coming up" });
  expect(
    within(coming).getByText("Atlas couldn't read your calendar, so no meeting briefs are listed."),
  ).toBeVisible();
});

it("a routine switched on or off reads Coming up again", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS]);
  routines.upcoming = WEEK;
  const { user } = await openRoutines(routines);
  await screen.findByRole("region", { name: "Coming up" });
  await user.click(screen.getByRole("switch", { name: "Quiet-thread follow-up" }));
  await waitFor(() => expect(routines.upcomingAsked).toEqual([7, 7]));
});
