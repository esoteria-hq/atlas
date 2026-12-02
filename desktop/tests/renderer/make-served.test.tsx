// An engine older than the window (FIX-SPEC-R6 S24, Make's half): make.kinds and brand.get answered
// with method-not-found are "absent", the interim build runs with no error, and neither is asked
// again this session; served, they replace the table and the Teach row.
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
  useBrandKit,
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
  expect(MAKE_READS).toEqual({ makeKinds: null, brand: null });
});

it("takes method-not-found as absent and asks once a session", async () => {
  const read = vi.fn(missing);
  expect(await readServed("make.kinds", read)).toBeNull();
  expect(await readServed("make.kinds", read)).toBeNull();
  expect(read).toHaveBeenCalledOnce();
});

it("lets any other failure through", async () => {
  await expect(
    readServed("brand.get", () => Promise.reject(new EngineError(-32603, "broken"))),
  ).rejects.toThrow("broken");
});

it("draws the interim kinds and no kit when both methods are absent", async () => {
  const kinds = vi.fn(missing);
  const brand = vi.fn(missing);
  const served = renderHook(() => useServedKinds(kinds), { wrapper: wrapper() });
  const kit = renderHook(() => useBrandKit(brand), { wrapper: wrapper() });
  await waitFor(() => expect(kinds).toHaveBeenCalled());
  await waitFor(() => expect(brand).toHaveBeenCalled());
  expect(kindsFor(served.result.current)).toEqual(kindsFor(null));
  expect(kit.result.current).toBeNull();
});

it("uses a served list and a served kit", async () => {
  const served = renderHook(
    () => useServedKinds(() => Promise.resolve([{ id: "deck", word: "Deck", available: true }])),
    { wrapper: wrapper() },
  );
  await waitFor(() =>
    expect(kindsFor(served.result.current).map((kind) => kind.word)).toEqual(["Anything", "Deck"]),
  );
  const kit = renderHook(
    () =>
      useBrandKit(() =>
        Promise.resolve({
          palette: ["#121117"],
          type: ["Satoshi"],
          logos: [],
          learned_from: "acme.com",
          updated_at: 1,
        }),
      ),
    { wrapper: wrapper() },
  );
  await waitFor(() => expect(kit.result.current?.learned_from).toBe("acme.com"));
});
