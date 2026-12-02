// A long session compressed while Atlas answers: the quiet compacting line, the whole conversation
// still shown, and no edit on the messages compression summarized.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { sessionLog, engineDoes, openSessionPage, said } from "./open-session";

/** The transcript entry showing `text`. */
const messageSaying = (text: string) => {
  const message = within(sessionLog()).getByText(text).closest("article");
  if (!message) throw new Error(`no message says ${text}`);
  return message;
};

const canEdit = (text: string) =>
  within(messageSaying(text)).queryByRole("button", { name: "Edit message" }) !== null;

/** Opens the Session page on a stored session where the rep asked about Acme, then Globex. */
async function openAcme(engine: FakeEngine) {
  engine.seed("acme", [
    ["rep", "How is Acme doing?"],
    ["atlas", "Acme renews in March."],
    ["rep", "And Globex?"],
    ["atlas", "Globex is stalled."],
  ]);
  const page = await openSessionPage(engine);
  await page.user.click(await screen.findByRole("button", { name: "How is Acme doing?" }));
  await waitFor(() => expect(said()).toHaveLength(4));
  return page;
}

describe("compression", () => {
  it("while Atlas compacts the conversation a quiet line says so and every message stays", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openAcme(engine);
    await user.type(messageBox(), "And Initech?{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() => run.compacting());
    expect(within(sessionLog()).getByRole("status")).toHaveTextContent(
      "Compacting earlier conversation…",
    );
    expect(said()).toEqual([
      "youHow is Acme doing?",
      "atlasAcme renews in March.",
      "youAnd Globex?",
      "atlasGlobex is stalled.",
      "youAnd Initech?",
      "atlasCompacting earlier conversation…",
    ]);

    await engineDoes(() => run.compacted(2));
    expect(said()[5]).toBe("atlas");
    await engineDoes(() => run.complete("Initech signs on Friday."));
    expect(said()).toHaveLength(6);
    expect(said()[0]).toBe("youHow is Acme doing?");
  });

  it("a compression that never finishes gives way to the reply's first words", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openAcme(engine);
    await user.type(messageBox(), "And Initech?{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() => run.compacting());
    await engineDoes(() => run.delta("Initech "));

    expect(said()[5]).toBe("atlasInitech");
    expect(canEdit("How is Acme doing?")).toBe(true);
  });

  it("once compression is done the messages it compacted can't be edited", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openAcme(engine);
    await user.type(messageBox(), "And Initech?{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() => run.compacting());
    await engineDoes(() => run.compacted(2));
    await engineDoes(() => run.complete("Initech signs on Friday."));

    expect(canEdit("How is Acme doing?")).toBe(false);
    expect(canEdit("And Globex?")).toBe(true);
    expect(canEdit("And Initech?")).toBe(true);
    // Live 2026-11-06: keys added once a message became editable narrowed its bubble, and its
    // words jumped. Editable or not, a message keeps the same key places beside its words.
    const places = (text: string) =>
      within(messageSaying(text)).getAllByRole("button", { hidden: true }).length;
    expect(places("How is Acme doing?")).toBe(places("And Globex?"));
  });

  it("a stored session's compacted messages have no edit", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [
      ["rep", "How is Acme doing?"],
      ["atlas", "Acme renews in March."],
      ["rep", "And Globex?"],
      ["atlas", "Globex is stalled."],
    ]);
    engine.compact("acme", 3);
    const { user } = await openSessionPage(engine);

    await user.click(await screen.findByRole("button", { name: "How is Acme doing?" }));
    await waitFor(() => expect(said()).toHaveLength(4));

    expect(canEdit("How is Acme doing?")).toBe(false);
    expect(canEdit("And Globex?")).toBe(false);
    // Regenerate would ask a compacted message again.
    expect(screen.queryByRole("button", { name: "Ask it again" })).not.toBeInTheDocument();
  });
});
