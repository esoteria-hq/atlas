// A chat's first read sends little: opening a chat asks the engine for its newest turns only
// (`NEWEST_TURNS`), draws them, and keeps them in the page copy; the earlier messages' key brings
// the turns before them a page at a time (`OLDER_TURNS`), and a card still waiting further up is
// read in, so the voice and the light reach it. A page read again (Atlas said something) keeps the
// earlier messages the user brought in. A chat grown past 60 messages draws only those in view
// (`fake-layout.ts`): each says how many the whole holds.
import { cleanup, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type {
  ApprovalCard,
  HistoryPart,
  MessageRole,
  SessionHistoryResult,
} from "../../src/contract/generated";
import { NEWEST_TURNS, OLDER_TURNS } from "../../src/renderer/api/chat-pages";
import { $actable } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { fakeLayout } from "./fake-layout";
import { memoryShelf } from "./memory-shelf";
import { openMainWindow } from "./open-main-window";
import { engineDoes, messageBox, openFromRail, said, sessionLog } from "./open-session";

type Said = [MessageRole, string, HistoryPart[]?];

/** `turns` questions and answers, oldest first. */
const chat = (turns: number): Said[] =>
  Array.from({ length: turns }, (_, n): Said[] => [
    ["rep", `Question ${n}`],
    ["atlas", `Answer ${n}`],
  ]).flat();

/** Each history read the window asked for: how many turns, and before which message. */
const historyReads = (engine: FakeEngine) =>
  engine.requests.flatMap((request) =>
    request.method === "session.history" && "turns" in request.params
      ? [{ turns: request.params.turns, before: request.params.before }]
      : [],
  );

const earlierKey = () =>
  within(sessionLog()).queryByRole("button", { name: "Show earlier messages" });

/** How many messages the chat holds, as its newest message says among them all. */
const holds = () =>
  [...sessionLog().querySelectorAll("article")].at(-1)?.getAttribute("aria-setsize");

async function openChat(messages: Said[], prepare: (engine: FakeEngine) => void = () => {}) {
  fakeLayout();
  const engine = new FakeEngine();
  engine.seed("acme", messages, "Acme");
  prepare(engine);
  const page = await openMainWindow({ engine });
  await openFromRail("Acme");
  await waitFor(() => expect(said().at(-1)).toBe(`atlas${messages.at(-1)?.[1]}`));
  return { ...page, engine };
}

describe("a chat's first read", () => {
  beforeEach(() => vi.stubGlobal("indexedDB", undefined));
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("asks for the chat's newest turns only, and draws them under the earlier messages' key", async () => {
    const { engine } = await openChat(chat(100));

    expect(historyReads(engine)).toEqual([{ turns: NEWEST_TURNS, before: null }]);
    expect(said()).toHaveLength(2 * NEWEST_TURNS);
    expect(said()[0]).toBe(`youQuestion ${100 - NEWEST_TURNS}`);
    expect(earlierKey()).toBeInTheDocument();
  });

  it("brings the turns before them a page at a time when the user asks for earlier messages", async () => {
    const { engine, user } = await openChat(chat(100));
    const firstShown = engine.repMessageIds("acme")[100 - NEWEST_TURNS];

    await user.click(earlierKey() as HTMLElement);

    await waitFor(() => expect(holds()).toBe("200"));
    expect(historyReads(engine).at(-1)).toEqual({ turns: OLDER_TURNS, before: firstShown });
    expect(earlierKey()).toBeNull();
  });

  it("keeps the earlier messages the user brought in when Atlas says something new", async () => {
    const { engine, user } = await openChat(chat(100));
    await user.click(earlierKey() as HTMLElement);
    await waitFor(() => expect(holds()).toBe("200"));

    await engineDoes(() => engine.atlasSaid("acme", "Acme signed the renewal."));

    await waitFor(() => expect(said().at(-1)).toBe("atlasAcme signed the renewal."));
    expect(holds()).toBe("201");
    expect(earlierKey()).toBeNull();
  });

  it("keeps every turn the user saw when the chat is read again after they kept talking", async () => {
    const { engine, user } = await openChat(chat(100));
    for (const n of [1, 2, 3]) {
      await user.type(messageBox(), `Follow-up ${n}{Enter}`);
      const run = await engine.nextRun();
      await engineDoes(() => run.complete(`Reply ${n}`));
    }
    await waitFor(() => expect(said().at(-1)).toBe("atlasReply 3"));

    // The newest page read again starts three turns later than the one the chat opened on.
    await engineDoes(() => engine.atlasSaid("acme", "Acme signed the renewal."));

    await waitFor(() => expect(said().at(-1)).toBe("atlasAcme signed the renewal."));
    expect(said()[0]).toBe(`youQuestion ${100 - NEWEST_TURNS}`);
    expect(said()).toHaveLength(2 * (NEWEST_TURNS + 3) + 1);
    expect(earlierKey()).toBeInTheDocument();
  });

  it("looks for a waiting card it can't find one page up, once per chat", async () => {
    const card: ApprovalCard = {
      ...structuredClone(PRICING_DRAFT),
      id: "card-lost",
      session_id: "acme",
      summary: "Email to dana@acme.com: Renewal terms",
    };
    // Waiting, but asked in no reply the chat holds (its message was compacted away).
    const { engine } = await openChat(chat(300), (fake) => {
      fake.cards.set(card.id, structuredClone(card));
      fake.seed("globex", [["rep", "Draft the Globex follow-up"]], "Globex");
    });
    await waitFor(() => expect(historyReads(engine)).toHaveLength(2));
    await engineDoes(() => undefined);
    expect(historyReads(engine).map(({ turns }) => turns)).toEqual([NEWEST_TURNS, OLDER_TURNS]);

    await openFromRail("Globex");
    await waitFor(() => expect(said()).toEqual(["youDraft the Globex follow-up"]));
    await openFromRail("Acme");
    await waitFor(() => expect(said().at(-1)).toBe("atlasAnswer 299"));
    await engineDoes(() => undefined);

    // Opened again, it reads its newest page only: the miss is remembered.
    expect(historyReads(engine).map(({ turns }) => turns)).toEqual([
      NEWEST_TURNS,
      OLDER_TURNS,
      NEWEST_TURNS,
      NEWEST_TURNS,
    ]);
    expect(earlierKey()).toBeInTheDocument();
  });

  it("reads in the turns up to a card still waiting further up, so the light reaches it", async () => {
    const card: ApprovalCard = {
      ...structuredClone(PRICING_DRAFT),
      id: "card-renewal",
      session_id: "acme",
      summary: "Email to dana@acme.com: Renewal terms",
    };
    // The card is in Answer 150, fifty turns up: past the newest page, inside the next one.
    const withCard = chat(200).map(([role, words]): Said =>
      words === "Answer 150"
        ? [
            role,
            words,
            [
              { kind: "approval", card },
              { kind: "text", text: words },
            ],
          ]
        : [role, words],
    );
    const { engine } = await openChat(withCard, (fake) =>
      fake.cards.set(card.id, structuredClone(card)),
    );

    expect(
      await within(sessionLog()).findByRole("region", { name: card.summary }),
    ).toBeInTheDocument();
    expect($actable.get()).toContain(card.id);
    // It read what reaching the card took, and no further.
    expect(historyReads(engine).map(({ turns }) => turns)).toEqual([NEWEST_TURNS, OLDER_TURNS]);
    expect(earlierKey()).toBeInTheDocument();
  });

  it("keeps the newest turns in the page copy, so the next window opens with them", async () => {
    const shelf = memoryShelf();
    const engine = new FakeEngine();
    engine.seed("acme", chat(100), "Acme");
    await openMainWindow({ engine, pageCopy: shelf });
    await openFromRail("Acme");

    const copy = await waitFor(() => {
      const kept = [...shelf.reads.values()].find(({ read }) => read.queryKey[0] === "chat-page");
      expect(kept).toBeDefined();
      return kept?.read.state.data as SessionHistoryResult;
    });
    expect(copy.messages).toHaveLength(2 * NEWEST_TURNS);
    expect(copy.older).not.toBeNull();
  });
});
