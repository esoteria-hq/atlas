// Atlas suggests asks for a page only once the user stayed on it, never for one passed through.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { PageRef } from "../../src/renderer/api/page-ask";
import type { EngineClient } from "../../src/shared/engine-client";
import { atlasSuggests } from "./atlas-suggests";

const PAGE: PageRef = { kind: "brief", title: "Your Friday brief", lines: ["Call Acme."] };

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubEnv("MODE", "production");
  vi.resetModules();
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.useRealTimers();
});

async function visit() {
  const { useSuggestedAsks } = await import("../../src/renderer/app/page-ask/use-suggested-asks");
  const { EngineContext } = await import("../../src/renderer/api/engine-context");
  const { chatApi } = await import("../../src/renderer/api/chat-engine");
  const { asked, suggestAsks } = atlasSuggests({});
  const engine = {} as EngineClient;
  chatApi.override(engine, { suggestAsks });
  const client = new QueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>
      <EngineContext value={engine}>{children}</EngineContext>
    </QueryClientProvider>
  );
  return { asked, ...renderHook(() => useSuggestedAsks(PAGE), { wrapper }) };
}

it("asks nothing for a page left within 800 ms", async () => {
  const page = await visit();
  await act(() => vi.advanceTimersByTimeAsync(799));
  page.unmount();
  await act(() => vi.advanceTimersByTimeAsync(5_000));

  expect(page.asked).toEqual([]);
});

it("asks once for a page stayed on 800 ms", async () => {
  const page = await visit();
  await act(() => vi.advanceTimersByTimeAsync(800));

  expect(page.asked).toEqual([PAGE]);
});
