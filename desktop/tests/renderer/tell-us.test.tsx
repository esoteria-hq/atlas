// Tell us: the rail's foot always offers it, open or folded; it opens a small box for a few words,
// Send sends them to Esoteria once (feedback.send, under one request key) and thanks the user,
// Send waits while the box is blank, and a note that couldn't go keeps its words with Try again.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { RpcMethods } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, settle, statuses } from "./open-main-window";

const rail = () => screen.getByRole("navigation", { name: "Atlas" });
const box = () => screen.getByRole("dialog", { name: "Tell us" });
const sent = (engine: FakeEngine) =>
  engine.requests.flatMap((request) =>
    request.method === "feedback.send"
      ? [request.params as RpcMethods["feedback.send"]["params"]]
      : [],
  );

describe("Tell us", () => {
  it("sends the user's words once and thanks them", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });
    await user.click(within(rail()).getByRole("button", { name: "Tell us" }));
    expect(box()).toHaveTextContent("Tell us what you think. A few words is plenty.");

    await user.type(within(box()).getByRole("textbox"), "Loved the morning brief");
    await user.click(within(box()).getByRole("button", { name: "Send" }));

    await waitFor(() => expect(statuses()).toContain("Thanks, we read every note."));
    expect(screen.queryByRole("dialog", { name: "Tell us" })).not.toBeInTheDocument();
    expect(engine.feedback.notes).toEqual(["Loved the morning brief"]);
    expect(sent(engine)).toEqual([{ words: "Loved the morning brief" }]);
    const keys = engine.requestKeys.sent.filter(({ method }) => method === "feedback.send");
    expect(keys).toEqual([{ method: "feedback.send", key: expect.any(String) }]);
  });

  it("keeps Send off while the box is blank, and Return starts a new line", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });
    await user.click(within(rail()).getByRole("button", { name: "Tell us" }));
    const send = within(box()).getByRole("button", { name: "Send" });
    expect(send).toBeDisabled();

    const words = within(box()).getByRole("textbox");
    await user.type(words, "   ");
    expect(send).toBeDisabled();

    await user.clear(words);
    await user.type(words, "Fast{Enter}and clear");
    expect(words).toHaveValue("Fast\nand clear");
    expect(send).toBeEnabled();
    expect(sent(engine)).toEqual([]);

    await user.click(within(box()).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog", { name: "Tell us" })).not.toBeInTheDocument();
    expect(sent(engine)).toEqual([]);
  });

  it("keeps the words when the note couldn't go, and Try again sends it", async () => {
    const engine = new FakeEngine();
    engine.feedback.refusal = "The profile could not keep it.";
    const { user } = await openMainWindow({ engine });
    await user.click(within(rail()).getByRole("button", { name: "Tell us" }));
    await user.type(within(box()).getByRole("textbox"), "Slow to start");
    await user.click(within(box()).getByRole("button", { name: "Send" }));

    expect(await within(box()).findByText(/Couldn't send your note/)).toBeInTheDocument();
    expect(box()).not.toHaveTextContent("The profile could not keep it.");
    expect(within(box()).getByRole("textbox")).toHaveValue("Slow to start");

    engine.feedback.refusal = null;
    await user.click(within(box()).getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(statuses()).toContain("Thanks, we read every note."));
    expect(engine.feedback.notes).toEqual(["Slow to start"]);
  });

  // ESO-582: a note sent while the window's first socket opens waits for it, and the window said
  // nothing meanwhile, so Send looked like it did nothing.
  it("says Atlas is connecting the moment a note waits for the connection", async () => {
    const engine = new FakeEngine();
    const letOpen = engine.holdOpening();
    const { user } = await openMainWindow({ engine });
    await user.click(within(rail()).getByRole("button", { name: "Tell us" }));
    await user.type(within(box()).getByRole("textbox"), "Slow to start");
    // The open dialog hides the rest of the window from a screen reader; the top bar still shows.
    expect(
      screen.queryByRole("status", { name: "Connecting", hidden: true }),
    ).not.toBeInTheDocument();

    await user.click(within(box()).getByRole("button", { name: "Send" }));
    expect(
      await screen.findByRole("status", { name: "Connecting", hidden: true }, { timeout: 500 }),
    ).toHaveTextContent("Connecting to Atlas…");

    letOpen();
    await waitFor(() => expect(statuses()).toContain("Thanks, we read every note."));
    expect(screen.queryByRole("status", { name: "Connecting" })).not.toBeInTheDocument();
    expect(engine.feedback.notes).toEqual(["Slow to start"]);
  });

  // ESO-582: a note waiting for the connection couldn't be cancelled; Cancel was off until it went.
  it("Cancel while the note waits for the connection: it never goes, even once Atlas connects", async () => {
    const engine = new FakeEngine();
    const letOpen = engine.holdOpening();
    const { user } = await openMainWindow({ engine });
    await user.click(within(rail()).getByRole("button", { name: "Tell us" }));
    await user.type(within(box()).getByRole("textbox"), "Never mind");
    await user.click(within(box()).getByRole("button", { name: "Send" }));
    await screen.findByRole("status", { name: "Connecting", hidden: true });

    await user.click(within(box()).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog", { name: "Tell us" })).not.toBeInTheDocument();

    letOpen();
    await waitFor(() => expect(engine.sockets.at(-1)?.readyState).toBe(WebSocket.OPEN));
    for (let turn = 0; turn < 10; turn += 1) await settle();
    expect(sent(engine)).toEqual([]);
    expect(engine.feedback.notes).toEqual([]);
    expect(statuses()).not.toContain("Thanks, we read every note.");
    expect(statuses()).not.toContain("Couldn't send your note. Your words are still here.");
  });

  it("keeps Cancel off once the note has gone to Atlas and waits for its answer", async () => {
    const engine = new FakeEngine();
    const answer: { now?: () => void } = {};
    const keep = engine.handlers["feedback.send"];
    engine.handlers["feedback.send"] = (params, exchange) =>
      void (answer.now = () => keep(params, exchange));
    const { user } = await openMainWindow({ engine });
    await user.click(within(rail()).getByRole("button", { name: "Tell us" }));
    await user.type(within(box()).getByRole("textbox"), "On its way");
    await user.click(within(box()).getByRole("button", { name: "Send" }));
    await waitFor(() => expect(sent(engine)).toEqual([{ words: "On its way" }]));

    expect(within(box()).getByRole("button", { name: "Cancel" })).toBeDisabled();
    await act(async () => answer.now?.());
    await waitFor(() => expect(statuses()).toContain("Thanks, we read every note."));
  });

  it("is in the folded rail too", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });
    await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
    await user.click(await within(rail()).findByRole("button", { name: "Tell us" }));
    await user.type(within(box()).getByRole("textbox"), "Rail folded");
    await user.click(within(box()).getByRole("button", { name: "Send" }));
    await waitFor(() => expect(engine.feedback.notes).toEqual(["Rail folded"]));
  });
});
