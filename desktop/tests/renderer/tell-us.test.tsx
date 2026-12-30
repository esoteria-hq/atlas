// Tell us: in Settings for a hosted Atlas, never in the rail.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { RpcMethods } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, searchTo, settle, statuses } from "./open-main-window";

const rail = () => screen.getByRole("navigation", { name: "Atlas" });
const settingsNav = () => screen.getByRole("navigation", { name: "Settings" });
const section = () => screen.getByRole("region", { name: "Tell us" });
const sent = (engine: FakeEngine) =>
  engine.requests.flatMap((request) =>
    request.method === "feedback.send"
      ? [request.params as RpcMethods["feedback.send"]["params"]]
      : [],
  );

async function openTellUs(options: Parameters<typeof openMainWindow>[0] = {}) {
  const page = await openMainWindow(options);
  // Named by ⌘K and by links in Atlas's answers; Settings' own list leaves it to the account menu.
  await searchTo(page.user, "Tell us");
  await screen.findByRole("region", { name: "Tell us" });
  expect(within(settingsNav()).queryByRole("button", { name: "Tell us" })).toBeNull();
  return page;
}

describe("Tell us", () => {
  it("lives in Settings rather than the rail, sends the user's words once, clears and thanks them", async () => {
    const engine = new FakeEngine();
    const { user } = await openTellUs({ engine });
    expect(within(rail()).queryByRole("button", { name: "Tell us" })).not.toBeInTheDocument();
    expect(section()).toHaveTextContent("Tell us what you think. A few words is plenty.");

    const note = within(section()).getByRole("textbox", { name: "Your note" });
    await user.type(note, "Loved the morning brief");
    await user.click(within(section()).getByRole("button", { name: "Send" }));

    await waitFor(() => expect(statuses()).toContain("Thanks, we read every note."));
    expect(note).toHaveValue("");
    expect(engine.feedback.notes).toEqual(["Loved the morning brief"]);
    expect(sent(engine)).toEqual([{ words: "Loved the morning brief" }]);
    const keys = engine.requestKeys.sent.filter(({ method }) => method === "feedback.send");
    expect(keys).toEqual([{ method: "feedback.send", key: expect.any(String) }]);
  });

  it("keeps Send off while the box is blank, and Return starts a new line", async () => {
    const engine = new FakeEngine();
    const { user } = await openTellUs({ engine });
    const send = within(section()).getByRole("button", { name: "Send" });
    expect(send).toBeDisabled();

    const words = within(section()).getByRole("textbox", { name: "Your note" });
    await user.type(words, "   ");
    expect(send).toBeDisabled();

    await user.clear(words);
    await user.type(words, "Fast{Enter}and clear");
    expect(words).toHaveValue("Fast\nand clear");
    expect(send).toBeEnabled();
    expect(sent(engine)).toEqual([]);
  });

  it("keeps the words when the note couldn't go, and Try again sends it", async () => {
    const engine = new FakeEngine();
    engine.feedback.refusal = "The profile could not keep it.";
    const { user } = await openTellUs({ engine });
    await user.type(within(section()).getByRole("textbox", { name: "Your note" }), "Slow to start");
    await user.click(within(section()).getByRole("button", { name: "Send" }));

    expect(await within(section()).findByText(/Couldn't send your note/)).toBeInTheDocument();
    expect(section()).not.toHaveTextContent("The profile could not keep it.");
    expect(within(section()).getByRole("textbox", { name: "Your note" })).toHaveValue(
      "Slow to start",
    );

    engine.feedback.refusal = null;
    await user.click(within(section()).getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(statuses()).toContain("Thanks, we read every note."));
    expect(engine.feedback.notes).toEqual(["Slow to start"]);
  });

  it("says Atlas is connecting the moment a note waits for the connection", async () => {
    const engine = new FakeEngine();
    const letOpen = engine.holdOpening();
    const { user } = await openTellUs({ engine });
    await user.type(within(section()).getByRole("textbox", { name: "Your note" }), "Slow to start");
    expect(
      screen.queryByRole("status", { name: "Connecting", hidden: true }),
    ).not.toBeInTheDocument();

    await user.click(within(section()).getByRole("button", { name: "Send" }));
    expect(
      await screen.findByRole("status", { name: "Connecting", hidden: true }, { timeout: 500 }),
    ).toHaveTextContent("Connecting to Atlas…");

    letOpen();
    await waitFor(() => expect(statuses()).toContain("Thanks, we read every note."));
    expect(screen.queryByRole("status", { name: "Connecting" })).not.toBeInTheDocument();
    expect(engine.feedback.notes).toEqual(["Slow to start"]);
  });

  it("Cancel while the note waits for the connection: it never goes, even once Atlas connects", async () => {
    const engine = new FakeEngine();
    const letOpen = engine.holdOpening();
    const { user } = await openTellUs({ engine });
    await user.type(within(section()).getByRole("textbox", { name: "Your note" }), "Never mind");
    await user.click(within(section()).getByRole("button", { name: "Send" }));
    await screen.findByRole("status", { name: "Connecting", hidden: true });

    await user.click(within(section()).getByRole("button", { name: "Cancel" }));
    expect(within(section()).getByRole("textbox", { name: "Your note" })).toHaveValue("Never mind");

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
    const { user } = await openTellUs({ engine });
    await user.type(within(section()).getByRole("textbox", { name: "Your note" }), "On its way");
    await user.click(within(section()).getByRole("button", { name: "Send" }));
    await waitFor(() => expect(sent(engine)).toEqual([{ words: "On its way" }]));

    expect(within(section()).getByRole("button", { name: "Cancel" })).toBeDisabled();
    await act(async () => answer.now?.());
    await waitFor(() => expect(statuses()).toContain("Thanks, we read every note."));
  });

  it("is in Settings on the web too", async () => {
    const engine = new FakeEngine();
    const { user } = await openTellUs({ engine, platform: "web" });
    expect(
      within(section()).queryByRole("checkbox", {
        name: /Include desktop & engine logs and device diagnostics/i,
      }),
    ).not.toBeInTheDocument();
    await user.type(within(section()).getByRole("textbox", { name: "Your note" }), "From the web");
    await user.click(within(section()).getByRole("button", { name: "Send" }));
    await waitFor(() => expect(engine.feedback.notes).toEqual(["From the web"]));
  });

  it("offers opt-in diagnostics default OFF on desktop and preserves words on failure", async () => {
    const calls: Array<{ words: string; includeDiagnostics: boolean }> = [];
    let failNext = true;
    const { user } = await openTellUs({
      engine: new FakeEngine(),
      bridge: {
        feedback: {
          send: async (input) => {
            calls.push(input);
            if (failNext) {
              failNext = false;
              return {
                ok: false,
                error: "Atlas couldn't be reached, so your feedback wasn't sent.",
              };
            }
            return { ok: true, diagnosticsIncluded: input.includeDiagnostics };
          },
        },
      },
    });

    const toggle = within(section()).getByRole("checkbox", {
      name: /Include desktop & engine logs and device diagnostics/i,
    });
    expect(toggle).not.toBeChecked();

    const note = within(section()).getByRole("textbox", { name: "Your note" });
    await user.type(note, "Desktop opt-in check");
    await user.click(within(section()).getByRole("button", { name: "Send" }));

    expect(
      await within(section()).findByText(
        "Atlas couldn't be reached, so your feedback wasn't sent.",
      ),
    ).toBeInTheDocument();
    expect(note).toHaveValue("Desktop opt-in check");
    expect(calls).toEqual([{ words: "Desktop opt-in check", includeDiagnostics: false }]);

    await user.click(toggle);
    expect(toggle).toBeChecked();
    await user.click(within(section()).getByRole("button", { name: "Try again" }));

    await waitFor(() => expect(statuses()).toContain("Thanks, we read every note."));
    expect(note).toHaveValue("");
    expect(toggle).not.toBeChecked();
    expect(calls).toEqual([
      { words: "Desktop opt-in check", includeDiagnostics: false },
      { words: "Desktop opt-in check", includeDiagnostics: true },
    ]);
  });
});
