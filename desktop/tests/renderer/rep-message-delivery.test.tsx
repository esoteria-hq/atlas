// Delivery status badges and Resend/Delete controls on user chat messages, both isolated and on
// the live Session page.

import { waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { FakeEngine } from "./fake-engine";

import { signIn } from "./open-main-window";
import { engineDoes, openFromRail, openSessionPage, sessionLog } from "./open-session";

describe("user message delivery states", () => {
  afterEach(() => {
    signIn.verdict = "signed-in";
  });

  it("queues a message typed in an open chat while offline and flushes it when back online", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "Earlier question"]], "Acme");
    const { user, messageBox } = await openSessionPage(engine);
    await openFromRail("Acme");
    await waitFor(() => expect(within(sessionLog()).getByText("Earlier question")).toBeVisible());

    signIn.verdict = "unreachable";
    engine.refusing = true;
    await engineDoes(() => engine.drop());

    await user.type(messageBox(), "Queued offline note{Enter}");
    expect(await within(sessionLog()).findByText("Queued offline note")).toBeVisible();
    expect(
      within(sessionLog()).getByText("Sent while offline · Will send when back online"),
    ).toBeVisible();

    signIn.verdict = "signed-in";
    engine.refusing = false;
    const run = await engine.nextRun();
    expect(run.prompt).toBe("Queued offline note");
    await waitFor(() =>
      expect(
        within(sessionLog()).queryByText("Sent while offline · Will send when back online"),
      ).not.toBeInTheDocument(),
    );
  });

  it("lets the user resend or delete a failed message directly from the session transcript", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "Earlier question"]], "Acme");
    const { user, messageBox } = await openSessionPage(engine);
    await openFromRail("Acme");
    await waitFor(() => expect(within(sessionLog()).getByText("Earlier question")).toBeVisible());

    engine.submitRefusal = "Try again shortly.";
    await user.type(messageBox(), "Retry this prompt{Enter}");

    const alert = await within(sessionLog()).findByRole("alert");
    expect(alert).toHaveTextContent("Failed to send");
    expect(alert).toHaveTextContent("Try again shortly.");

    engine.submitRefusal = null;
    await user.click(within(sessionLog()).getByRole("button", { name: "Resend message" }));
    const run = await engine.nextRun();
    expect(run.prompt).toBe("Retry this prompt");
    await engineDoes(() => run.complete("Done."));
    await waitFor(() => expect(within(sessionLog()).queryByRole("alert")).not.toBeInTheDocument());

    engine.submitRefusal = "Cannot accept.";
    await user.type(messageBox(), "Delete this prompt{Enter}");
    await within(sessionLog()).findByRole("alert");

    await user.click(within(sessionLog()).getByRole("button", { name: "Delete message" }));
    expect(within(sessionLog()).queryByText("Delete this prompt")).not.toBeInTheDocument();
  });
});
