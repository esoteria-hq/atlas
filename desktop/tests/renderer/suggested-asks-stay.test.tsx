// Atlas suggests asks for a page only once the user stayed on it, never for one passed through.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { AskChip, PageRef } from "../../src/renderer/api/page-ask";
import type { AtlasSources } from "../../src/renderer/api/sources";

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
  const { SourcesContext } = await import("../../src/renderer/api/sources");
  const asked: PageRef[] = [];
  const sources = new Proxy(
    {
      suggestAsks: async (page: PageRef): Promise<readonly AskChip[]> => {
        asked.push(page);
        return [];
      },
    },
    { get: (target, name) => Reflect.get(target, name) ?? null },
  ) as unknown as AtlasSources;
  const client = new QueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>
      <SourcesContext value={sources}>{children}</SourcesContext>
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
