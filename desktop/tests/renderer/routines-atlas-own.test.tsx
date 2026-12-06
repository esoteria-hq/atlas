// Atlas's own on Routines: the pre-meeting brief's Change when (how long before, which meetings)
// and the post-meeting write-up's Change what (which meetings), each saved as the briefs' settings
// (`brief.configure`), with the row's words following from Atlas's answer.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { BriefSettings } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { FakeRoutines } from "./fake-routines";
import { MARKET, NOW, openRoutines, routine } from "./routines-world";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

const PRE = routine({
  id: "brief:pre",
  name: "Pre-meeting brief",
  builtIn: true,
  cadence: "The day before a first outside meeting, an hour before the rest",
});
const POST = routine({
  id: "brief:post",
  name: "Post-meeting brief",
  builtIn: true,
  cadence: "When the transcript is ready",
});

/** Atlas keeping the briefs' settings, whose built-ins say when they run from them as the engine's
 * `brief_cadence` does; every configure it was sent. */
function briefsKept(routines: FakeRoutines) {
  const engine = new FakeEngine();
  const sent: Partial<BriefSettings>[] = [];
  let settings: BriefSettings = {
    morning: true,
    pre: true,
    post: true,
    morning_time: "07:30",
    timezone: "UTC",
    pre_lead: "day_before",
    pre_meetings: "all",
    post_meetings: "all",
  };
  const cadence = (id: string) => {
    const outside = "meetings with someone outside your company";
    if (id === "brief:post")
      return settings.post_meetings === "external"
        ? "When the transcript of a meeting with someone outside your company is ready"
        : "When the transcript is ready";
    const lead = {
      "15_minutes": "15 minutes",
      "30_minutes": "30 minutes",
      "60_minutes": "An hour",
    };
    return settings.pre_lead === "day_before"
      ? "The day before a first outside meeting, an hour before the rest"
      : `${lead[settings.pre_lead]} before ${settings.pre_meetings === "external" ? outside : "each meeting"}`;
  };
  engine.handlers["brief.settings"] = (_, { answer }) => answer(settings);
  engine.handlers["brief.configure"] = (params, { answer }) => {
    const changes = Object.fromEntries(
      Object.entries(params).filter(([key, value]) => value != null && key !== "request_key"),
    );
    sent.push(changes);
    settings = { ...settings, ...changes };
    routines.routines = routines.routines.map((r) =>
      r.builtIn ? { ...r, cadence: cadence(r.id) } : r,
    );
    answer(settings);
  };
  return { engine, sent };
}

const rowOfOwn = (name: string): HTMLElement => {
  const own = screen.getByRole("region", { name: "Atlas's own" });
  const row = within(own).getByText(name).closest("li");
  if (!row) throw new Error(`no row for ${name}`);
  return row;
};

it("the pre-meeting brief's Change when sets how long before and which meetings, and its row follows", async () => {
  const routines = new FakeRoutines([MARKET, PRE, POST]);
  const { engine, sent } = briefsKept(routines);
  const { user } = await openRoutines(routines, {}, engine);
  await screen.findByRole("region", { name: "Atlas's own" });
  const pre = rowOfOwn("Pre-meeting brief");
  expect(
    within(pre).getByText("The day before a first outside meeting, an hour before the rest"),
  ).toBeVisible();

  await user.click(within(pre).getByRole("button", { name: "Change when" }));
  let menu = await screen.findByRole("menu", { name: "Change when" });
  expect(
    within(menu).getByRole("menuitemradio", { name: "The day before a first outside meeting" }),
  ).toBeChecked();
  expect(within(menu).getByRole("menuitemradio", { name: "Every meeting" })).toBeChecked();
  await user.click(within(menu).getByRole("menuitemradio", { name: "15 minutes before" }));
  await waitFor(() => expect(sent).toEqual([{ pre_lead: "15_minutes" }]));

  await user.click(
    within(rowOfOwn("Pre-meeting brief")).getByRole("button", { name: "Change when" }),
  );
  menu = await screen.findByRole("menu", { name: "Change when" });
  expect(within(menu).getByRole("menuitemradio", { name: "15 minutes before" })).toBeChecked();
  await user.click(
    within(menu).getByRole("menuitemradio", {
      name: "Only meetings with someone outside your company",
    }),
  );
  await waitFor(() =>
    expect(sent).toEqual([{ pre_lead: "15_minutes" }, { pre_meetings: "external" }]),
  );
  expect(
    await within(rowOfOwn("Pre-meeting brief")).findByText(
      "15 minutes before meetings with someone outside your company",
    ),
  ).toBeVisible();
});

it("the post-meeting brief's Change what sets which meetings get a write-up", async () => {
  const routines = new FakeRoutines([MARKET, PRE, POST]);
  const { engine, sent } = briefsKept(routines);
  const { user } = await openRoutines(routines, {}, engine);
  await screen.findByRole("region", { name: "Atlas's own" });

  await user.click(
    within(rowOfOwn("Post-meeting brief")).getByRole("button", { name: "Change what" }),
  );
  const menu = await screen.findByRole("menu", { name: "Change what" });
  expect(within(menu).getByRole("menuitemradio", { name: "Every recorded meeting" })).toBeChecked();
  await user.click(
    within(menu).getByRole("menuitemradio", {
      name: "Only meetings with someone outside your company",
    }),
  );

  await waitFor(() => expect(sent).toEqual([{ post_meetings: "external" }]));
  expect(
    await within(rowOfOwn("Post-meeting brief")).findByText(
      "When the transcript of a meeting with someone outside your company is ready",
    ),
  ).toBeVisible();
});

it("offers no Change while the briefs' settings can't be read", async () => {
  const routines = new FakeRoutines([MARKET, PRE, POST]);
  const engine = new FakeEngine();
  engine.handlers["brief.settings"] = (_, { refuse }) =>
    refuse({ code: -32000, message: "Atlas can't be reached" });
  await openRoutines(routines, {}, engine);
  await screen.findByRole("region", { name: "Atlas's own" });
  expect(screen.queryByRole("button", { name: "Change when" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Change what" })).toBeNull();
});
