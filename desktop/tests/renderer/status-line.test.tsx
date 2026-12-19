// The Status line beside the moving orb while Atlas works in a chat: Atlas's own
// line or the engine's phrase for a kind of step, shown as "Checking your calendar…", the orb alone
// for plain work, each line held at least 800 ms, kept while the user sends a follow-up, and gone
// with the orb when the turn ends.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { TaskView } from "../../src/contract/generated";
import { ariaLine } from "../../src/shared/status-line";
import { FakeEngine } from "./fake-engine";
import {
  engineDoes,
  openFromRail,
  openSessionPage,
  openTeammateSession,
  sessionLog,
  wait,
} from "./open-session";

const working = () => within(sessionLog()).queryByRole("status", { name: /^Atlas / });

const waitingJob = (overrides: Partial<TaskView> = {}): TaskView => ({
  steps: [],
  id: "job",
  session_id: "acme",
  instruction: "Check Initech renewal",
  parent_id: null,
  status: "waiting",
  wait_reason: "children",
  result: "",
  stop_requested: false,
  iterations: 1,
  spent_usd: 0,
  reserved_usd: 0,
  created_at: 1,
  updated_at: 2,
  ...overrides,
});

describe("the Status line", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("shows what Atlas is doing beside the orb and goes when the turn ends", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "When does Acme renew?{Enter}");
    const run = await engine.nextRun();
    expect(working()).toHaveAccessibleName("Atlas is working");
    expect(working()).toHaveTextContent("");

    await engineDoes(() => run.send("Checking the Acme thread now."));
    await engineDoes(() => run.status("is reading the Acme thread"));

    await waitFor(() => expect(working()).toHaveTextContent("Reading the Acme thread"));
    expect(working()).toHaveAccessibleName("Atlas is reading the Acme thread");

    await engineDoes(() => run.send("Acme renews on 1 March."));
    await engineDoes(() => run.status(null));
    await engineDoes(() => run.complete());

    expect(working()).not.toBeInTheDocument();
    expect(screen.queryByText(/Reading the Acme thread/)).not.toBeInTheDocument();
  });

  it("holds each line at least 800 ms before the next replaces it", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Find Acme's renewal{Enter}");
    const run = await engine.nextRun();
    vi.useFakeTimers();

    await engineDoes(() => run.status("is digging around"));
    await engineDoes(() => run.status("is doing some reading"));
    await engineDoes(() => run.status("is on its cloud computer"));

    expect(working()).toHaveTextContent("Digging around");
    await wait(799);
    expect(working()).toHaveTextContent("Digging around");
    await wait(1);
    expect(working()).toHaveTextContent("On its cloud computer");
  });

  it("keeps the line and the moving orb while the user sends a follow-up", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "When does Acme renew?{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.status("is reading the Acme thread"));
    await waitFor(() => expect(working()).toHaveTextContent("Reading the Acme thread"));

    await user.type(messageBox(), "And Globex?{Enter}");
    await waitFor(() => expect(run.corrections).toEqual(["And Globex?"]));
    await engineDoes(() => undefined);

    expect(within(sessionLog()).getByText("And Globex?")).toBeInTheDocument();
    expect(working()).toHaveTextContent("Reading the Acme thread");
  });

  it("a chat opened while Atlas works shows the line it is on", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "Hi"]], "Acme");
    const run = engine.runElsewhere("acme", "When does Acme renew?");
    run.status("is checking your calendar");
    await openSessionPage(engine);

    await openFromRail("Acme");

    await waitFor(() => expect(working()).toHaveTextContent("Checking your calendar"));
  });

  it("formats ariaLine cleanly for both 'is ...' and capitalized gerund lines", () => {
    expect(ariaLine("is checking Gmail")).toBe("Atlas is checking Gmail");
    expect(ariaLine("is checking Gmail...")).toBe("Atlas is checking Gmail");
    expect(ariaLine("Checking Gmail")).toBe("Atlas is checking Gmail");
    expect(ariaLine("Checking Gmail…")).toBe("Atlas is checking Gmail");
  });

  it("updates status line and cloud computer indicator between runs without reloading history", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "acme",
      [
        ["rep", "Check Initech renewal"],
        ["atlas", "Checking in the background."],
      ],
      "Acme",
    );
    engine.tasks.set("job", waitingJob({ status_line: null }));
    await openSessionPage(engine);
    await openFromRail("Acme");
    await waitFor(() => expect(working()).toHaveAccessibleName("Atlas is working"));
    const historiesBefore = engine.calls.filter((call) => call === "session.history").length;
    vi.useFakeTimers();

    await engineDoes(() =>
      engine.setStatusLine("acme", "is checking Initech's renewal page", true),
    );
    expect(working()).toHaveTextContent("Checking Initech's renewal page");
    expect(working()).toHaveAccessibleName("Atlas is checking Initech's renewal page");
    expect(screen.getByRole("button", { name: "Cloud computer" })).toHaveAccessibleDescription(
      /Atlas is using its cloud computer right now/,
    );
    expect(engine.calls.filter((call) => call === "session.history")).toHaveLength(historiesBefore);

    await wait(800);
    await engineDoes(() => engine.setStatusLine("acme", null));
    expect(working()).toHaveAccessibleName("Atlas is working");
    expect(working()).toHaveTextContent("");
    expect(engine.calls.filter((call) => call === "session.history")).toHaveLength(historiesBefore);
  });

  it("hydrates session status_line and on_cloud_computer from session.resume when inflight is null", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "acme",
      [
        ["rep", "Check Initech renewal"],
        ["atlas", "Checking in the background."],
      ],
      "Acme",
    );
    engine.seed(
      "globex",
      [
        ["rep", "Hi"],
        ["atlas", "Hello."],
      ],
      "Globex",
    );
    engine.tasks.set("job", waitingJob({ status_line: null }));
    engine.setStatusLine("acme", "is checking Initech's pricing page", true);
    await openSessionPage(engine);

    await openFromRail("Acme");

    await waitFor(() => expect(working()).toHaveTextContent("Checking Initech's pricing page"));
    expect(working()).toHaveAccessibleName("Atlas is checking Initech's pricing page");
    expect(screen.getByRole("button", { name: "Cloud computer" })).toHaveAccessibleDescription(
      /Atlas is using its cloud computer right now/,
    );

    await openFromRail("Globex");
    await waitFor(() => expect(within(sessionLog()).getByText("Hello.")).toBeVisible());
    expect(working()).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cloud computer" })).toBeNull();
  });

  it("shows live streaming statusLine and statusNote inside FullBox when the side pane is expanded", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openTeammateSession(engine);
    await user.type(messageBox(), "Check Acme's pricing page{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() => run.status("is checking Acme's pricing page", true));
    await user.click(screen.getByRole("button", { name: "Cloud computer" }));
    const pane = await screen.findByRole("complementary", { name: "Cloud computer" });
    await user.click(within(pane).getByRole("button", { name: "Expand" }));

    const fullBox = document.querySelector<HTMLElement>("[data-full-box]");
    expect(fullBox).not.toBeNull();
    const box = within(fullBox as HTMLElement);
    await waitFor(() =>
      expect(
        box.getByRole("status", { name: "Atlas is checking Acme's pricing page" }),
      ).toHaveTextContent("Checking Acme's pricing page"),
    );

    await engineDoes(() => run.compacting());
    await waitFor(() =>
      expect(
        box.getByRole("status", { name: "Compacting earlier conversation…" }),
      ).toHaveTextContent("Compacting earlier conversation…"),
    );
  });
});
