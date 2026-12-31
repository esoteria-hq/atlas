// Home's row of leaves: the arrows go along it, one card at a time stands over it, and the clock
// pulled to an hour lifts what came in then. A call has one leaf, its brief in it.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { thingAt } from "../../src/renderer/store/home-day";
import { atlasWork, routineRun } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { holdUp, minutesAgo, output, pressLeaf, report } from "./home-today-world";
import { FakeMeetings } from "./fake-meetings";
import { openMainWindow } from "./open-main-window";

const NOW = new Date(2026, 10, 4, 12);

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

const leaf = (name: RegExp) => screen.findByRole("button", { name });

async function aDay() {
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "Draft the renewal"]], "Acme");
  holdUp(engine);
  report(engine, "Pipeline check.md", "Pipeline check", 60);
  routineRun(engine, "contoso-run", "Weekly prospects", {
    title: "Contoso is ready to expand",
    communication: "Ana Silva wrote that Contoso's EU team wants the same plan.",
    scheduled_at: minutesAgo(180),
  });
  const opened = await openMainWindow({ engine, served: { meetings: "engine" } });
  await output();
  return opened;
}

describe("going along the row", () => {
  it("goes from leaf to leaf with the arrows, to the keys at its end and back", async () => {
    const { user } = await aDay();
    const waits = await leaf(/^HubSpot stopped/);
    const wrote = await leaf(/^Pipeline check/);
    const found = await leaf(/^Contoso is ready/);
    waits.focus();
    await user.keyboard("{ArrowRight}");
    expect(wrote).toHaveFocus();
    await user.keyboard("{ArrowRight}");
    expect(found).toHaveFocus();
    await user.keyboard("{ArrowRight}");
    expect(screen.getByRole("group", { name: "More" })).toContainElement(
      document.activeElement as HTMLElement,
    );
    await user.keyboard("{ArrowLeft}{ArrowLeft}{ArrowLeft}{ArrowLeft}");
    expect(waits).toHaveFocus();
  });

  it("goes on from an open card: what opens here opens, what doesn't is only gone to", async () => {
    const { user } = await aDay();
    const found = await leaf(/^Contoso is ready/);
    await pressLeaf(user, found);
    expect(await screen.findByRole("region", { name: "Contoso is ready to expand" })).toBeVisible();
    await user.keyboard("{ArrowLeft}");
    expect(await leaf(/^Pipeline check/)).toHaveFocus();
    expect(screen.queryByRole("region", { name: "Contoso is ready to expand" })).toBeNull();
    await user.keyboard("{ArrowRight}{Enter}");
    expect(await screen.findByRole("region", { name: "Contoso is ready to expand" })).toBeVisible();
  });

  it("has one card open at a time, and a press on the open page puts it away", async () => {
    const { user } = await aDay();
    await pressLeaf(user, await leaf(/^Contoso is ready/));
    await screen.findByRole("region", { name: "Contoso is ready to expand" });
    await user.click(await leaf(/^HubSpot stopped/));
    expect(
      await screen.findByRole("region", { name: "HubSpot stopped letting Atlas in" }),
    ).toBeVisible();
    expect(screen.queryByRole("region", { name: "Contoso is ready to expand" })).toBeNull();
    const world = document.querySelector("[data-home]");
    if (!world) throw new Error("no Home");
    fireEvent.pointerDown(world, { button: 0 });
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "HubSpot stopped letting Atlas in" })).toBeNull(),
    );
  });

  it("holds what waits as one stack, however many wait: one leaf in front and the rest behind it", async () => {
    const engine = new FakeEngine();
    holdUp(engine);
    atlasWork(
      engine,
      "lost-slack",
      {
        title: "Slack stopped letting Atlas in",
        needs_you: true,
        stuck: { fix: "connect", reason: "Slack no longer accepts it.", connector: "slack" },
      },
      { status: "waiting", wait_reason: "connect" },
    );
    await openMainWindow({ engine });
    const waits = await screen.findByRole("region", { name: "Needs you" });
    expect(await within(waits).findAllByRole("listitem")).toHaveLength(2);
    expect(waits.querySelectorAll('[data-behind="0"]')).toHaveLength(1);
    expect(within(waits).getByRole("button", { name: "See all 2 in Needs you" })).toBeVisible();
    expect(within(waits).getByRole("button", { name: /^All 2/ })).toBeVisible();
  });
});

describe("a call with a brief", () => {
  it("is one leaf, which holds the brief and opens it", async () => {
    const engine = new FakeEngine();
    report(engine, "Acme pilot review.md", "pre-brief", 30, {
      kind: "pre",
      preview: "Priya wants a lower price.",
    });
    const [doc] = engine.documents.values();
    if (!doc) throw new Error("the brief");
    Object.assign(doc, { meeting_id: "acme" });
    const meetings = new FakeMeetings([
      {
        id: "acme",
        title: "Acme pilot review",
        start: new Date(2026, 10, 4, 14).toISOString(),
        end: new Date(2026, 10, 4, 15).toISOString(),
        attendees: ["priya@acme.com"],
        brief: { state: "ready" },
      },
    ]);
    const { user } = await openMainWindow({
      engine,
      served: { meetings: "engine" },
      sources: meetings.sources,
    });
    const call = await leaf(/^2 pm Acme pilot review$/);
    await waitFor(() => expect(call).toHaveTextContent("Priya wants a lower price."));
    expect(screen.queryByRole("button", { name: /^Acme pilot review/ })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Read the brief" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Acme pilot review" }),
    ).toBeVisible();
  });
});

describe("what waits, answered from its leaf", () => {
  it("gives its place, and the focus, to the next", async () => {
    const engine = new FakeEngine();
    for (const app of ["HubSpot", "Slack"])
      atlasWork(
        engine,
        `lost-${app}`,
        {
          title: `${app} stopped letting Atlas in`,
          needs_you: true,
          stuck: { fix: "connect", reason: `${app} no longer accepts it.`, connector: "slack" },
        },
        { status: "waiting", wait_reason: "connect" },
      );
    const { user } = await openMainWindow({ engine });
    const waits = await screen.findByRole("region", { name: "Needs you" });
    const [first] = await within(waits).findAllByRole("button", { name: /stopped letting/ });
    const was = first?.getAttribute("aria-label");
    expect(first).toHaveTextContent(/no longer accepts it/);
    const [notNow] = within(waits).getAllByRole("button", { name: "Not now" });
    if (!notNow) throw new Error("no way to put it off");
    await user.click(notNow);
    await waitFor(() => {
      const [next] = within(waits).getAllByRole("button", { name: /stopped letting/ });
      expect(next?.getAttribute("aria-label")).not.toBe(was);
      expect(next).toHaveFocus();
    });
  });
});

describe("the rule under the clock", () => {
  it("is pressed at an hour and pulled from there, and Escape lets go of it", async () => {
    await aDay();
    Element.prototype.setPointerCapture = () => undefined;
    const rule = document.querySelector<HTMLElement>("[data-day-rule]");
    if (!rule) throw new Error("no rule");
    vi.spyOn(rule, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 240, 14));
    const clock = () => document.querySelector("[data-clock]")?.textContent;
    fireEvent.pointerDown(rule, { button: 0, pointerId: 1, clientX: 90 });
    expect(clock()).toBe("9:00");
    fireEvent.pointerMove(rule, { pointerId: 1, clientX: 150 });
    expect(clock()).toBe("3:00");
    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => expect(clock()).toBe("12:00"));
    fireEvent.pointerMove(rule, { pointerId: 1, clientX: 90 });
    expect(clock()).toBe("12:00");
    Reflect.deleteProperty(Element.prototype, "setPointerCapture");
  });
});

describe("the clock and the row", () => {
  const thing = (hour: number, ends?: number) => ({ hour, ends, title: "", light: undefined });

  it("finds a meeting while it is on, and otherwise the nearest thing that came in", () => {
    const things = { brief: thing(9), report: thing(9.5), call: thing(14, 14.5) };
    expect(thingAt(9.1, things)).toBe("brief");
    expect(thingAt(9.4, things)).toBe("report");
    expect(thingAt(14.2, things)).toBe("call");
    expect(thingAt(14.6, things)).toBeNull();
    expect(thingAt(12, things)).toBeNull();
  });

  it("lifts what came in at the hour it is pulled to, says it, and puts it down as it comes back to now", async () => {
    await aDay();
    Element.prototype.setPointerCapture = () => undefined;
    const face = document.querySelector<HTMLElement>("[data-clock]");
    if (!face) throw new Error("no clock");
    const found = (await leaf(/^Contoso is ready/)).closest(".home-leaf");
    fireEvent.pointerDown(face, { button: 0, pointerId: 1, clientX: 400 });
    fireEvent.pointerMove(face, { pointerId: 1, clientX: 400 - 3 * 26 });
    expect(document.querySelector("[data-day]")).toHaveTextContent("Contoso is ready to expand");
    expect(found).toHaveAttribute("data-lifted");
    fireEvent.pointerUp(face, { pointerId: 1 });
    await waitFor(() => expect(document.querySelector("[data-clock]")).toHaveTextContent("12:00"));
    expect(found).not.toHaveAttribute("data-lifted");
    Reflect.deleteProperty(Element.prototype, "setPointerCapture");
  });
});
