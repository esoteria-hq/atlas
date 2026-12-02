// The rep's thumbs on Atlas's answers, on the Session page: Good answer and Bad answer under a
// finished answer, pressed as the engine keeps them, taken off with a second press, and taken back
// when the engine refuses.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { RpcMethods } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openFromRail, openSessionPage, said, sessionLog } from "./open-session";

const thumb = (name: "Good answer" | "Bad answer") =>
  within(sessionLog()).getByRole("button", { name });

/** Every rating the desktop sent, in order. */
const ratings = (engine: FakeEngine) =>
  engine.requests.flatMap((request) =>
    request.method === "reply.rate" ? [request.params as RpcMethods["reply.rate"]["params"]] : [],
  );

/** The rep asks about Acme on a fresh session and Atlas answers. */
async function answered(engine: FakeEngine) {
  const page = await openSessionPage(engine);
  await page.user.type(page.messageBox(), "How is Acme doing?{Enter}");
  const run = await engine.nextRun();
  expect(within(sessionLog()).queryByRole("button", { name: "Good answer" })).toBeNull();
  await engineDoes(() => run.complete("Acme renews in March."));
  return { ...page, run };
}

describe("thumbs on an answer", () => {
  it("rate the answer to the rep's question, change it, and come off with a second press", async () => {
    const engine = new FakeEngine();
    const { user, run } = await answered(engine);
    expect(thumb("Good answer")).toHaveAttribute("aria-pressed", "false");
    expect(thumb("Bad answer")).toHaveAttribute("aria-pressed", "false");

    await user.click(thumb("Good answer"));
    await waitFor(() => expect(thumb("Good answer")).toHaveAttribute("aria-pressed", "true"));
    await user.click(thumb("Bad answer"));
    await waitFor(() => expect(thumb("Bad answer")).toHaveAttribute("aria-pressed", "true"));
    expect(thumb("Good answer")).toHaveAttribute("aria-pressed", "false");
    await user.click(thumb("Bad answer"));
    await waitFor(() => expect(thumb("Bad answer")).toHaveAttribute("aria-pressed", "false"));

    const question = ratings(engine)[0]?.message_id;
    expect(ratings(engine)).toEqual([
      { session_id: run.sessionId, message_id: question, rating: "up" },
      { session_id: run.sessionId, message_id: question, rating: "down" },
      { session_id: run.sessionId, message_id: question, rating: null },
    ]);
  });

  it("show the rating the engine kept when the session is opened again", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "globex",
      [
        ["rep", "And Globex?"],
        ["atlas", "Globex is stalled."],
      ],
      "Globex",
    );
    const { user, run } = await answered(engine);
    await engineDoes(() => engine.title(run.sessionId, "Acme"));
    await user.click(thumb("Good answer"));
    await waitFor(() => expect(ratings(engine)).toHaveLength(1));

    await openFromRail("Globex");
    await waitFor(() => expect(said()).toHaveLength(2));
    expect(thumb("Good answer")).toHaveAttribute("aria-pressed", "false");
    await openFromRail("Acme");
    await waitFor(() => expect(said()).toHaveLength(2));
    expect(thumb("Good answer")).toHaveAttribute("aria-pressed", "true");
  });

  it("go back to how they were when the engine refuses the rating", async () => {
    const engine = new FakeEngine();
    const { user } = await answered(engine);
    engine.ratingRefusal = "Atlas couldn't keep that.";

    await user.click(thumb("Bad answer"));

    await waitFor(() => expect(ratings(engine)).toHaveLength(1));
    await waitFor(() => expect(thumb("Bad answer")).toHaveAttribute("aria-pressed", "false"));
  });

  it("never show on the rep's own messages", async () => {
    const engine = new FakeEngine();
    await answered(engine);

    const [asked] = sessionLog().querySelectorAll("article");
    expect(within(asked as HTMLElement).queryByRole("button", { name: "Good answer" })).toBeNull();
    expect(screen.getAllByRole("button", { name: "Good answer" })).toHaveLength(1);
  });
});
