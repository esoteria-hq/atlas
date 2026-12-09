// An engine older than the window: make.kinds answered with method-not-found.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { RPC_ERROR_CODES } from "../../src/contract/generated";
import { EngineError } from "../../src/shared/engine-client";
import { kindsFor } from "../../src/renderer/app/make/kinds";
import {
  forgetAbsent,
  MAKE_READS,
  readServed,
  useServedKinds,
} from "../../src/renderer/app/make/served";

afterEach(forgetAbsent);

const missing = () => Promise.reject(new EngineError(RPC_ERROR_CODES.METHOD_NOT_FOUND, "no"));

function wrapper() {
  const client = new QueryClient();
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
}

it("reads nothing in the product today", () => {
  expect(MAKE_READS).toEqual({ makeKinds: null });
});

it("takes method-not-found as absent and asks once a session", async () => {
  const read = vi.fn(missing);
  expect(await readServed("make.kinds", read)).toBeNull();
  expect(await readServed("make.kinds", read)).toBeNull();
  expect(read).toHaveBeenCalledOnce();
});

it("lets any other failure through", async () => {
  await expect(
    readServed("make.kinds", () => Promise.reject(new EngineError(-32603, "broken"))),
  ).rejects.toThrow("broken");
});

it("draws the interim kinds when make.kinds is absent", async () => {
  const kinds = vi.fn(missing);
  const served = renderHook(() => useServedKinds(kinds), { wrapper: wrapper() });
  await waitFor(() => expect(kinds).toHaveBeenCalled());
  expect(kindsFor(served.result.current)).toEqual(kindsFor(null));
});

it("uses a served list", async () => {
  const served = renderHook(
    () => useServedKinds(() => Promise.resolve([{ id: "deck", word: "Deck", available: true }])),
    { wrapper: wrapper() },
  );
  await waitFor(() =>
    expect(kindsFor(served.result.current).map((kind) => kind.word)).toEqual(["Anything", "Deck"]),
  );
});
