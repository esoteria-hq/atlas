// Chats that open at once: a chat's newest messages are kept in the page copy, so the next window
// opens it with what it last showed, the newest chats are read before the user opens them, and a
// deleted chat's copy goes with it.
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AskedQuestion } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { memoryShelf } from "./memory-shelf";
import { openMainWindow } from "./open-main-window";
import { said } from "./open-session";

/** The rail's chats, once the rail has drawn them (a busy machine draws it a moment late). */
const chats = async () => within(await screen.findByRole("group", { name: "Chats" }));
/** The chats whose newest messages the shelf holds, by session id. */
const copied = (shelf: ReturnType<typeof memoryShelf>) =>
  [...shelf.reads.values()]
    .filter(({ read }) => read.queryKey[0] === "chat-page")
    .map(({ read }) => read.queryKey[1]);
/** The chats whose history the window asked for, in order. */
const historyRead = (engine: FakeEngine) =>
  engine.requests.flatMap((request) =>
    request.method === "session.history" && "session_id" in request.params
      ? [request.params.session_id]
      : [],
  );

function engineWithAcme(): FakeEngine {
  const engine = new FakeEngine();
  engine.seed("acme", [
    ["rep", "How is Acme doing?"],
    ["atlas", "Acme renews in March."],
  ]);
  return engine;
}

/** Acme's chat, its job waiting on the user's answer to which contract version to follow. */
function acmeAsking(): FakeEngine {
  const engine = engineWithAcme();
  engine.tasks.set("t1", {
    steps: [],
    id: "t1",
    session_id: "acme",
    instruction: "Draft the renewal",
    parent_id: null,
    status: "waiting",
    wait_reason: "answer",
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 2,
  });
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Which contract version?",
          options: ["Current", "Previous"],
          answer_kind: "choice" as const,
        } as AskedQuestion,
      ],
    });
  return engine;
}

/** Acme's asking chat on an Atlas that never lists its tasks, its questions (asked or answered) or
 * the rail's marks. */
function silentAcme(): FakeEngine {
  const engine = acmeAsking();
  engine.handlers["task.list"] = () => undefined;
  engine.handlers["task.questions"] = () => undefined;
  engine.handlers["task.answered"] = () => undefined;
  engine.handlers["session.marks"] = () => undefined;
  return engine;
}

describe("chats that open at once", () => {
  beforeEach(() => vi.stubGlobal("indexedDB", undefined));
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("opens a chat the last window showed with what it showed, and the engine's copy replaces it", async () => {
    const shelf = memoryShelf();
    const first = await openMainWindow({ engine: engineWithAcme(), pageCopy: shelf });
    await first.user.click(
      await (await chats()).findByRole("button", { name: "How is Acme doing?" }),
    );
    await waitFor(() => expect(said()).toHaveLength(2));
    await waitFor(() => expect(copied(shelf)).toEqual(["acme"]));
    cleanup();

    // Another computer carried the chat on; this window's server is slow to say so.
    const engine = engineWithAcme();
    engine.seed("acme", [
      ["rep", "Did it move?"],
      ["atlas", "It moved to April."],
    ]);
    const history = engine.handlers["session.history"];
    const held: (() => void)[] = [];
    engine.handlers["session.history"] = (params, exchange) =>
      void held.push(() => history(params, exchange));
    const next = await openMainWindow({ engine, pageCopy: shelf });

    await next.user.click(
      await (await chats()).findByRole("button", { name: "How is Acme doing?" }),
    );

    expect(said()).toEqual(["youHow is Acme doing?", "atlasAcme renews in March."]);
    expect(screen.queryByText("Opening the session")).toBeNull();
    await waitFor(() => expect(held).toHaveLength(1));
    held[0]?.();
    await waitFor(() => expect(said()).toHaveLength(4));
    expect(said().slice(2)).toEqual(["youDid it move?", "atlasIt moved to April."]);
  });

  it("reads the ten newest chats while the window is idle, so they open before Atlas answers", async () => {
    vi.stubGlobal("requestIdleCallback", (run: IdleRequestCallback) =>
      setTimeout(() => run({ didTimeout: false, timeRemaining: () => 50 }), 0),
    );
    vi.stubGlobal("cancelIdleCallback", (handle: number) => clearTimeout(handle));
    const engine = new FakeEngine();
    // Seeded oldest first: the engine lists the last one first.
    for (let chat = 1; chat <= 11; chat++) engine.seed(`chat-${chat}`, [["rep", `Chat ${chat}`]]);
    engine.seed("acme", [
      ["rep", "How is Acme doing?"],
      ["atlas", "Acme renews in March."],
    ]);
    const { user } = await openMainWindow({ engine });

    await waitFor(() => expect(historyRead(engine)).toHaveLength(10));
    expect(historyRead(engine)).not.toContain("chat-2");
    engine.answering = false;
    await user.click((await chats()).getByRole("button", { name: "How is Acme doing?" }));

    expect(said()).toEqual(["youHow is Acme doing?", "atlasAcme renews in March."]);
  });

  it("deleting a chat deletes its copy from this computer", async () => {
    const shelf = memoryShelf();
    const { user } = await openMainWindow({ engine: engineWithAcme(), pageCopy: shelf });
    await user.click(await (await chats()).findByRole("button", { name: "How is Acme doing?" }));
    await waitFor(() => expect(copied(shelf)).toEqual(["acme"]));

    await user.dblClick(screen.getByRole("button", { name: "How is Acme doing?" }));
    await user.click(await screen.findByRole("menuitem", { name: "Delete" }));
    await user.click(screen.getByRole("button", { name: "Delete chat" }));

    await waitFor(() => expect(copied(shelf)).toEqual([]));
  });

  // ESO-484 (run 2026-11-26-06-09-15-35): a chat waiting on the user's answer drew its question
  // card, and the rail its "waits on you", 0.35 s after the chat, when Atlas listed its tasks.
  it("opens a chat with the question it waits on, and the rail says so, before Atlas answers", async () => {
    const shelf = memoryShelf();
    const first = await openMainWindow({ engine: acmeAsking(), pageCopy: shelf });
    await first.user.click(
      await (await chats()).findByRole("button", { name: "How is Acme doing?, waits on you" }),
    );
    await screen.findByRole("region", { name: "Which contract version?" });
    await waitFor(() =>
      expect([...shelf.reads.values()].map(({ read }) => read.queryKey[0])).toEqual(
        expect.arrayContaining(["durable-tasks", "task-questions"]),
      ),
    );
    cleanup();

    const next = await openMainWindow({ engine: silentAcme(), pageCopy: shelf });
    await next.user.click(
      await (await chats()).findByRole("button", { name: "How is Acme doing?, waits on you" }),
    );

    expect(
      await screen.findByRole("region", { name: "Which contract version?" }, { timeout: 300 }),
    ).toBeInTheDocument();
  });

  // ESO-484 (run 2026-11-26-06-52-09-35): a question answered within a second of a relaunch came
  // back, its card and the rail's "waits on you" drawn from the copy for a third of a second: the
  // chat's tasks and the marks were written a second after Atlas listed them again.
  it("never brings back a question the user answered, even in a window closed at once", async () => {
    const shelf = memoryShelf();
    const engine = acmeAsking();
    const first = await openMainWindow({ engine, pageCopy: shelf });
    await first.user.click(
      await (await chats()).findByRole("button", { name: "How is Acme doing?, waits on you" }),
    );
    const asks = await screen.findByRole("region", { name: "Which contract version?" });
    await waitFor(() =>
      expect([...shelf.reads.values()].map(({ read }) => read.queryKey.join(" "))).toEqual(
        expect.arrayContaining(["durable-tasks acme ", "chat-extras marks"]),
      ),
    );
    await first.user.click(within(asks).getByRole("button", { name: "Current" }));
    await screen.findByText("Your answer");
    cleanup();

    const next = await openMainWindow({ engine: silentAcme(), pageCopy: shelf });
    await next.user.click(
      await (await chats()).findByRole("button", { name: "How is Acme doing?" }),
    );
    await waitFor(() => expect(said()).toHaveLength(2));

    expect(screen.queryByRole("button", { name: "Current" })).toBeNull();
    expect((await chats()).queryByRole("button", { name: /waits on you/ })).toBeNull();
    // Its settled line too: run 2026-11-26-07-20-34-35 drew it 0.35 s after the chat.
    expect(await screen.findByText("Your answer", {}, { timeout: 300 })).toBeInTheDocument();
  });

  // ESO-484 (run 2026-11-26-06-52-09-35): the rail said "waits on you" 2.5 s after the answer, as
  // its marks were read only every 3 s.
  it("the rail stops saying a chat waits on the user as soon as its question is answered", async () => {
    const { user } = await openMainWindow({ engine: acmeAsking() });
    await user.click(
      await (await chats()).findByRole("button", { name: "How is Acme doing?, waits on you" }),
    );
    const asks = await screen.findByRole("region", { name: "Which contract version?" });
    await user.click(within(asks).getByRole("button", { name: "Current" }));

    expect(
      await (
        await chats()
      ).findByRole("button", { name: "How is Acme doing?" }, { timeout: 1_000 }),
    ).toBeInTheDocument();
  });
});
