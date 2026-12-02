// Editing one of the rep's messages and regenerating Atlas's last reply, on the Session page.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { sayTurn } from "./fake-turn-states";
import { sessionLog, engineDoes, openSessionPage, said } from "./open-session";

/** The transcript entry showing `text`. */
const messageSaying = (text: string) => {
  const message = within(sessionLog()).getByText(text).closest("article");
  if (!message) throw new Error(`no message says ${text}`);
  return message;
};

const editButton = (text: string) =>
  within(messageSaying(text)).getByRole("button", { name: "Edit message" });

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

describe("editing and regenerating", () => {
  it("the rep edits one of their messages and Atlas answers it in place of everything after", async () => {
    const engine = new FakeEngine();
    const { user } = await openAcme(engine);

    await user.click(editButton("How is Acme doing?"));
    const editor = within(sessionLog()).getByRole("textbox", { name: "Your message" });
    expect(editor).toHaveValue("How is Acme doing?");
    await user.clear(editor);
    await user.type(editor, "How is Initech doing?{Enter}");
    const run = await engine.nextRun();

    expect(said()).toEqual(["youHow is Initech doing?", "atlas"]);
    await engineDoes(() => run.complete("Initech signs on Friday."));
    expect(said()).toEqual(["youHow is Initech doing?", "atlasInitech signs on Friday."]);
    expect(run.prompt).toBe("How is Initech doing?");
    expect(run.replacing).toBe(1);
  });

  it("pointing at the rep's message offers Edit, Copy and Send again; Send again asks it anew", async () => {
    const engine = new FakeEngine();
    const { user } = await openAcme(engine);
    const asked = within(messageSaying("How is Acme doing?"));
    expect(asked.getAllByRole("button").map((key) => key.getAttribute("aria-label"))).toEqual([
      "Edit message",
      "Copy",
      "Send again",
    ]);

    await user.click(asked.getByRole("button", { name: "Send again" }));
    const run = await engine.nextRun();
    await engineDoes(() => run.complete("Acme renews in April."));

    expect(run.prompt).toBe("How is Acme doing?");
    expect(run.replacing).toBe(1);
    expect(said()).toEqual(["youHow is Acme doing?", "atlasAcme renews in April."]);
  });

  it("the keys sit to the left of the rep's message, so nothing under it pushes Atlas's answer down", async () => {
    const engine = new FakeEngine();
    await openAcme(engine);

    const message = messageSaying("How is Acme doing?");
    const bubble = within(message).getByText("How is Acme doing?");
    const keys = within(message).getByRole("button", { name: "Edit message" }).parentElement;
    if (!keys) throw new Error("the keys have no row");
    // The keys and the words share one row, the keys first (on the left, as Grok Bot's).
    expect(keys.parentElement).toBe(bubble.parentElement);
    expect(keys.compareDocumentPosition(bubble) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("a message the rep just sent can be edited once the engine has it", async () => {
    const engine = new FakeEngine();
    engine.seed("globex", [["rep", "Draft the Globex follow-up"]]);
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "How is Acme doing?{Enter}");
    await engineDoes(async () => (await engine.nextRun()).complete("Acme renews in March."));

    await user.click(editButton("How is Acme doing?"));
    await user.type(screen.getByRole("textbox", { name: "Your message" }), " And Initech?{Enter}");
    const run = await engine.nextRun();

    expect(run.prompt).toBe("How is Acme doing? And Initech?");
    // Globex's message is 1: the engine stored this one as 2 and said so when it took it.
    expect(run.replacing).toBe(2);
  });

  it("regenerate asks the rep's last message again in place of Atlas's last reply", async () => {
    const engine = new FakeEngine();
    const { user } = await openAcme(engine);

    await user.click(screen.getByRole("button", { name: "Ask it again" }));
    const run = await engine.nextRun();
    expect(said().slice(2)).toEqual(["youAnd Globex?", "atlas"]);
    await engineDoes(() => run.complete("Globex moved to Q3."));

    expect(run.prompt).toBe("And Globex?");
    expect(run.replacing).toBe(3);
    expect(said()).toEqual([
      "youHow is Acme doing?",
      "atlasAcme renews in March.",
      "youAnd Globex?",
      "atlasGlobex moved to Q3.",
    ]);
  });

  it("a reply a Comeback started offers no Ask it again: nobody asked for it", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [
      ["rep", "How is Acme doing?"],
      ["atlas", "Acme renews in March."],
      ["atlas", "Acme's renewal moved to April."],
    ]);
    const stored = engine.stored.session("acme").messages;
    const comeback = stored.at(-1);
    if (!comeback) throw new Error("nothing seeded");
    comeback.comeback = { item_id: "item-1", item: "Acme's renewal", next_check_at: null };
    const { user } = await openSessionPage(engine);
    await user.click(await screen.findByRole("button", { name: "How is Acme doing?" }));
    await within(sessionLog()).findByText("Acme's renewal moved to April.");

    expect(screen.queryByRole("button", { name: "Ask it again" })).not.toBeInTheDocument();
  });

  it("while Atlas answers, edit is disabled and Ask it again waits for the answer", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openAcme(engine);

    await user.type(messageBox(), "Who signs at Acme?{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.delta("Dana "));

    const edits = within(sessionLog()).getAllByRole("button", { name: "Edit message" });
    expect(edits).toHaveLength(3);
    for (const edit of edits) expect(edit).toBeDisabled();
    // The answer being written has no keys until it ends.
    expect(screen.queryByRole("button", { name: "Ask it again" })).not.toBeInTheDocument();
    await engineDoes(() => run.complete("Dana signs."));
    expect(editButton("Who signs at Acme?")).toBeEnabled();
    expect(screen.getByRole("button", { name: "Ask it again" })).toBeEnabled();
  });

  it("Escape puts a message being edited back as it was, and nothing is sent", async () => {
    const engine = new FakeEngine();
    const { user } = await openAcme(engine);

    await user.click(editButton("And Globex?"));
    await user.type(screen.getByRole("textbox", { name: "Your message" }), " And Initech?");
    await user.keyboard("{Escape}");

    expect(screen.queryByRole("textbox", { name: "Your message" })).not.toBeInTheDocument();
    expect(said()[2]).toBe("youAnd Globex?");
    expect(engine.calls).not.toContain("prompt.submit");
  });

  it("an edit Atlas refuses leaves the session as it was and says why", async () => {
    const engine = new FakeEngine();
    const { user } = await openAcme(engine);
    engine.runElsewhere("acme", "Who signs at Acme?");

    await user.click(editButton("And Globex?"));
    await user.type(screen.getByRole("textbox", { name: "Your message" }), " And Initech?{Enter}");

    await waitFor(() =>
      expect(within(sessionLog()).getByRole("alert")).toHaveTextContent(
        "Atlas couldn't take this message. Atlas is still answering in this session.",
      ),
    );
    expect(said().slice(0, 4)).toEqual([
      "youHow is Acme doing?",
      "atlasAcme renews in March.",
      "youAnd Globex?",
      "atlasGlobex is stalled.",
    ]);
  });

  /** Nothing says Atlas is at work: no Stop in the message box, no working line, and the user's
   * messages can be edited again. */
  const idle = () => {
    expect(screen.queryByRole("button", { name: "Stop" })).not.toBeInTheDocument();
    expect(screen.queryByText(/is working/i)).not.toBeInTheDocument();
    for (const edit of within(sessionLog()).getAllByRole("button", { name: "Edit message" }))
      expect(edit).toBeEnabled();
  };

  it.each([
    [
      "Ask it again",
      async (user: Awaited<ReturnType<typeof openAcme>>["user"]) =>
        user.click(screen.getByRole("button", { name: "Ask it again" })),
    ],
    [
      "an edit",
      async (user: Awaited<ReturnType<typeof openAcme>>["user"]) => {
        await user.click(editButton("And Globex?"));
        await user.type(screen.getByRole("textbox", { name: "Your message" }), " Now?{Enter}");
      },
    ],
    [
      "a new message",
      async (user: Awaited<ReturnType<typeof openAcme>>["user"]) =>
        user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "And Initech?{Enter}"),
    ],
  ])("%s the engine refuses puts the chat back as it was, not working", async (_, act) => {
    const engine = new FakeEngine();
    const { user } = await openAcme(engine);
    // An engine that says turn states: its idle chat says nothing more once a submit is refused.
    await engineDoes(() => sayTurn(engine, "acme", { state: "idle", ended: "answered" }));
    engine.submitRefusal = "That message can't be sent here.";

    await act(user);

    await waitFor(() =>
      expect(within(sessionLog()).getByRole("alert")).toHaveTextContent(
        "That message can't be sent here.",
      ),
    );
    idle();
  });
});
