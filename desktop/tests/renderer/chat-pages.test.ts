// The window keeps the newest pages of only the chats the user opened last: older ones let go,
// here and in the page copy, so memory and the next launch don't grow with every chat opened.
import { QueryClient, QueryObserver } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { chatCopies, KEPT_CHAT_PAGES } from "../../src/renderer/api/chat-pages";
import type { SessionHistoryResult } from "../../src/contract/generated";

const page = (): SessionHistoryResult => ({ messages: [], older: null });

afterEach(() => vi.useRealTimers());

describe("kept chat pages", () => {
  it("keeps only the newest chats' pages", () => {
    vi.useFakeTimers();
    const queries = new QueryClient();
    const copies = chatCopies(queries);

    for (let chat = 0; chat < KEPT_CHAT_PAGES + 5; chat++) {
      vi.setSystemTime(1_000 * (chat + 1));
      copies.write(`chat-${chat}`, page());
    }

    expect(copies.read("chat-0")).toBeUndefined();
    expect(copies.read("chat-4")).toBeUndefined();
    expect(copies.read("chat-5")).toBeDefined();
    expect(copies.read(`chat-${KEPT_CHAT_PAGES + 4}`)).toBeDefined();
    const kept = queries.getQueryCache().findAll({ queryKey: ["chat-page"] });
    expect(kept).toHaveLength(KEPT_CHAT_PAGES);
  });

  it("never lets go of a page a screen is showing", () => {
    vi.useFakeTimers();
    const queries = new QueryClient();
    const copies = chatCopies(queries);
    vi.setSystemTime(1_000);
    copies.write("open", page());
    const showing = new QueryObserver(queries, { queryKey: ["chat-page", "open"], enabled: false });
    const stop = showing.subscribe(() => undefined);

    for (let chat = 0; chat < KEPT_CHAT_PAGES + 5; chat++) {
      vi.setSystemTime(2_000 + 1_000 * chat);
      copies.write(`chat-${chat}`, page());
    }

    expect(copies.read("open")).toBeDefined();
    stop();
  });
});
