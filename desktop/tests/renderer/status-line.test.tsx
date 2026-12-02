// The Status line beside the moving orb while Atlas works in a chat, Grok Bot's way: Atlas's own
// line or the engine's phrase for a kind of step, shown as "Checking your calendar…", the orb alone
// for plain work, each line held at least 800 ms, kept while the user sends a follow-up, and gone
// with the orb when the turn ends (GLOSSARY: Status line).
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openFromRail, openSessionPage, sessionLog, wait } from "./open-session";

/** The orb under the reply while Atlas works, with what it says beside it. */
const working = () => within(sessionLog()).queryByRole("status", { name: /^Atlas / });

describe("the Status line", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("shows what Atlas is doing beside the orb and goes when the turn ends", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "When does Acme renew?{Enter}");
    const run = await engine.nextRun();
    // Plain work: the orb alone.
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
    // The line that waited was replaced while it waited: the newest shows.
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
});
