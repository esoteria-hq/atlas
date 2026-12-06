// The chat's Cloud computer entry: a chat that used the cloud computer, by Atlas's
// own browsing or a helper it handed browsing to, has an entry at its top that opens the Screen in
// the side pane, after the Screen was closed and after a reload too; it says whether the computer
// is sleeping, waking up or awake, and is lit while Atlas or a helper is on it. Opening it only
// watches: nothing wakes the computer. The reply itself carries no compact computer card.
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ComputerLifecycle } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import type { FakeRun } from "./fake-run";
import { openMainWindow } from "./open-main-window";
import { engineDoes, openFromRail, openSessionPage, sessionLog, wait } from "./open-session";

afterEach(() => {
  vi.useRealTimers();
});

const PRICING = "https://acme.com/pricing";
const BUSY = /Atlas is using its cloud computer right now/;
/** The engine's Status line phrase while Atlas or a helper is on the cloud computer. */
const ON_IT = "is on its cloud computer";
/** Words Atlas set itself with SetStatus while on the cloud computer. */
const OWN_WORDS = "is checking the pricing page";
/** The orb under the reply while Atlas works, with what the Status line says beside it. */
const statusLine = () => within(sessionLog()).queryByRole("status", { name: /^Atlas / });

const entry = () => screen.getByRole("button", { name: "Cloud computer" });
const noEntry = () => screen.queryByRole("button", { name: "Cloud computer" });
const screenPane = () => screen.queryByRole("complementary", { name: "Screen" });
/** The compact status card replies used to carry under Atlas's own browsing. */
const compactCard = () => within(sessionLog()).queryByRole("group", { name: "Cloud computer" });

/** The hand-off Atlas makes: a `Task` to a computerUse helper, which browses on its computer. */
const HAND_OFF = {
  subagent_type: "computerUse",
  description: "Acme's pricing",
  prompt: "Open Acme's pricing page and read me the plans",
  run_in_background: false,
};

/** What woke the cloud computer or took it from Atlas: none of it should come from watching. */
const woke = (engine: FakeEngine) =>
  engine.requests.filter(
    (request) =>
      request.method === "computer.presence" ||
      request.method === "screen.take_over" ||
      (request.method === "screen.open" &&
        !("wake" in request.params && request.params.wake === false)),
  );

/** The engine's word on the cloud computer for the run's chat, at `lifecycle`. */
const told = (engine: FakeEngine, run: FakeRun, lifecycle: ComputerLifecycle) =>
  engineDoes(() =>
    engine.publish(run.sessionId, "computer.update", {
      state: lifecycle,
      lifecycle,
      text: lifecycle === "ready" ? "Using the cloud computer" : "The cloud computer",
      page_title: lifecycle === "ready" ? "Acme pricing" : null,
      page_url: lifecycle === "ready" ? PRICING : null,
      task_id: "helper-task",
      route: "cloud",
      held_by: "atlas",
      ...(lifecycle === "ready" ? { held_by: "atlas" as const } : {}),
    }),
  );

/** A chat whose reply hands browsing to a computerUse helper; the helper browses (the Screen
 * opens on its own beside the chat). The run, still going, is returned. */
async function handedOff(engine: FakeEngine) {
  const page = await openSessionPage(engine);
  await page.user.type(page.messageBox(), "Open Acme's pricing{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => run.toolStart("hand", "Task", HAND_OFF));
  await engineDoes(() => run.status(ON_IT, true));
  await told(engine, run, "ready");
  return { ...page, run };
}

async function finished(run: FakeRun) {
  await engineDoes(() => run.toolComplete("hand", "Task", true, "Read the plans"));
  await engineDoes(() => run.status(ON_IT, false));
  await engineDoes(() => run.send("Acme has three plans: Starter, Team and Enterprise."));
  await engineDoes(() => run.status(null));
  await engineDoes(() => run.complete());
}

it("a chat that handed browsing to a helper has the entry, which opens the Screen again without waking anything", async () => {
  const engine = new FakeEngine();
  const { user, run } = await handedOff(engine);
  await finished(run);
  const pane = await screen.findByRole("complementary", { name: "Screen" });
  await user.click(within(pane).getByRole("button", { name: "Close" }));
  expect(screenPane()).toBeNull();

  await user.click(entry());

  expect(screenPane()).toBeInTheDocument();
  expect(entry()).toHaveAttribute("aria-expanded", "true");
  expect(woke(engine)).toEqual([]);
});

it("after a reload the entry is still there and opens the Screen without waking anything", async () => {
  const engine = new FakeEngine();
  const { run } = await handedOff(engine);
  engine.title(run.sessionId, "Acme pricing");
  await finished(run);

  cleanup();
  const { user } = await openMainWindow({ engine });
  await openFromRail("Acme pricing");
  await within(sessionLog()).findByText("Acme has three plans: Starter, Team and Enterprise.");
  expect(screenPane()).toBeNull();

  await user.click(entry());

  expect(screenPane()).toBeInTheDocument();
  expect(woke(engine)).toEqual([]);
});

it("is lit exactly while the engine says a step on the cloud computer runs, and 2.5 s after, from a chat's first message, whatever words Atlas set", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "Open Acme's pricing{Enter}");
  const run = await engine.nextRun();
  vi.useFakeTimers();
  await engineDoes(() => run.status(OWN_WORDS));
  expect(noEntry()).toBeNull();

  // Atlas's own words stay; no step or computer word has reached the chat: the flag alone.
  await engineDoes(() => run.status(OWN_WORDS, true));
  await wait(800);
  expect(statusLine()).toHaveTextContent("Checking the pricing page");
  expect(entry()).toHaveAccessibleDescription(BUSY);
  await wait(5_000);
  expect(entry()).toHaveAccessibleDescription(BUSY);

  await engineDoes(() => run.status(OWN_WORDS, false));
  await wait(2_450);
  expect(entry()).toHaveAccessibleDescription(BUSY);
  await wait(100);
  expect(entry()).not.toHaveAccessibleDescription(BUSY);
  // It used the computer: the entry stays.
  expect(entry()).toBeInTheDocument();
});

it("the Status line's phrase alone, with no word that a step is on the computer, lights nothing", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "Open Acme's pricing{Enter}");
  const run = await engine.nextRun();

  await engineDoes(() => run.status(ON_IT, false));

  expect(noEntry()).toBeNull();
});

it("is lit while the helper is on the computer, and not once it has finished", async () => {
  const engine = new FakeEngine();
  const { run } = await handedOff(engine);

  expect(entry()).toHaveAccessibleDescription(BUSY);

  vi.useFakeTimers();
  await finished(run);
  // It stays lit 2.5 s after its computer stops: still lit just before, not just after.
  await wait(2_450);
  expect(entry()).toHaveAccessibleDescription(BUSY);
  await wait(100);
  expect(entry()).not.toHaveAccessibleDescription(BUSY);
});

it("a helper started in the background keeps it lit while that helper runs, after its hand-off step ended", async () => {
  const engine = new FakeEngine();
  const { run } = await handedOff(engine);
  // The hand-off returns at once; the helper keeps browsing on its own (the entry stays
  // lit while a computerUse helper runs).
  const job = (id: string, status: "waiting" | "running" | "completed", helper: boolean) => ({
    steps: [],
    id,
    session_id: helper ? "helper-session" : run.sessionId,
    instruction: "Open Acme's pricing",
    parent_id: helper ? "job" : null,
    status,
    wait_reason: helper ? null : ("children" as const),
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 2,
    ...(helper ? { subagent_type: "computerUse" } : {}),
  });
  engine.tasks.set("job", job("job", "waiting", false));
  engine.tasks.set("helper", job("helper", "running", true));
  vi.useFakeTimers();
  await finished(run);

  await wait(4_000);
  expect(entry()).toHaveAccessibleDescription(BUSY);

  engine.tasks.set("helper", job("helper", "completed", true));
  await wait(4_000);
  expect(entry()).not.toHaveAccessibleDescription(BUSY);
  expect(entry()).toBeInTheDocument();
});

it("an old chat whose cloud computer sleeps says Sleeping after a reload, before anything changes", async () => {
  const engine = new FakeEngine();
  const { run } = await handedOff(engine);
  engine.title(run.sessionId, "Acme pricing");
  await finished(run);
  await told(engine, run, "sleeping");

  cleanup();
  await openMainWindow({ engine });
  await openFromRail("Acme pricing");

  await waitFor(() => expect(entry()).toHaveTextContent("Sleeping"));
  // The stage the engine held, without its page: the Screen doesn't open by itself, and the
  // entry alone says the stage (no hidden-Screen note beside it).
  expect(screenPane()).toBeNull();
  expect(screen.queryByRole("status", { name: "The cloud computer" })).toBeNull();
  expect(screen.queryByText("The cloud computer")).toBeNull();
});

it("can't be used: its description and tooltip say why, in the engine's words", async () => {
  const engine = new FakeEngine();
  const { run } = await handedOff(engine);
  const why = "The cloud computer has used its 200 hours for this month.";

  await engineDoes(() =>
    engine.publish(run.sessionId, "computer.update", {
      state: "out_of_hours",
      lifecycle: "out_of_hours",
      text: why,
      page_title: null,
      page_url: null,
      route: "cloud",
      held_by: "atlas",
    }),
  );

  expect(entry()).toHaveTextContent("Can't be used");
  expect(entry()).toHaveAccessibleDescription(new RegExp(why));
  await finished(run);
  await waitFor(() => expect(entry()).toHaveAttribute("title", why), { timeout: 4_000 });
  // No longer lit: its description names only what is drawn.
  const ids = entry().getAttribute("aria-describedby")?.split(" ") ?? [];
  expect(ids).toHaveLength(2);
  for (const id of ids) expect(document.getElementById(id)).not.toBeNull();
});

it("Atlas's own browsing brings the entry and lights it, with no card in the reply", async () => {
  const engine = new FakeEngine();
  const page = await openSessionPage(engine);
  await page.user.type(page.messageBox(), "Open Acme's pricing{Enter}");
  const run = await engine.nextRun();
  expect(noEntry()).toBeNull();

  await engineDoes(() => run.toolStart("nav", "OpenUrl", { url: PRICING }));
  await engineDoes(() => run.status(ON_IT, true));

  expect(entry()).toHaveAccessibleDescription(BUSY);
  await told(engine, run, "ready");
  await engineDoes(() => run.toolComplete("nav", "OpenUrl", true, "Opened the page"));
  await engineDoes(() => run.complete("Acme's pricing page is open."));
  expect(compactCard()).toBeNull();
  expect(entry()).toBeInTheDocument();
});

it("says whether the cloud computer is sleeping, waking up or awake, as the engine says its stage", async () => {
  const engine = new FakeEngine();
  const { run } = await handedOff(engine);
  expect(entry()).toHaveTextContent("Awake");

  for (const [stage, words] of [
    ["sleeping", "Sleeping"],
    ["starting", "Waking up…"],
    ["recovering", "Waking up…"],
    ["updating", "Waking up…"],
    ["ready", "Awake"],
  ] as const) {
    await told(engine, run, stage);
    expect(entry()).toHaveTextContent(words);
    expect(entry()).toHaveAccessibleDescription(new RegExp(words));
  }
});

it("a chat that never used the cloud computer has no entry", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "What's on my calendar today?{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => run.toolStart("cal", "ListCalendarEvents", {}));
  await engineDoes(() => run.toolComplete("cal", "ListCalendarEvents", true, "Found 2 events"));
  await engineDoes(() => run.send("Two meetings: Acme at 10, Globex at 3."));
  await engineDoes(() => run.complete());

  expect(noEntry()).toBeNull();
});

it("work on the cloud computer with nothing to watch brings no entry", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "Make the proposal as a PDF{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => run.toolStart("term", "Shell", { command: "soffice --convert-to pdf" }));
  await engineDoes(() => run.toolComplete("term", "Shell", true, "Converted it"));
  await engineDoes(() => run.complete());

  expect(noEntry()).toBeNull();
});
