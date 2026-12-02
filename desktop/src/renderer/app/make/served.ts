// What Make reads from an engine newer than this window knows (FIX-SPEC-R6 S24): `make.kinds`
// (engine ask 5e; needs Vivek: V31, V36) and `brand.get` (engine ask 6; needs Vivek: V35). Neither
// is in the generated contract yet, so neither is read in the product (`MAKE_READS` is empty):
// each is a typed read the day its method lands, one line here. An engine older than the window
// that answers method-not-found is taken as "absent" (the interim path runs, no error is shown)
// and is not asked again this session.
import { useQuery } from "@tanstack/react-query";
import { RPC_ERROR_CODES } from "../../../contract/generated";
import { EngineError } from "../../../shared/engine-client";
import type { ServedKind } from "./kinds";
import type { BrandKit } from "./YourLook";

export interface MakeReads {
  makeKinds: (() => Promise<readonly ServedKind[]>) | null;
  brand: (() => Promise<BrandKit | null>) | null;
}

/** Today's reads: none, until the engine serves them. */
export const MAKE_READS: MakeReads = { makeKinds: null, brand: null };

/** Methods an engine said it does not have, this session. */
const absent = new Set<string>();

/** The read's answer; null when the engine does not have the method (asked once a session). */
export async function readServed<T>(method: string, read: () => Promise<T>): Promise<T | null> {
  if (absent.has(method)) return null;
  try {
    return await read();
  } catch (error) {
    if (error instanceof EngineError && error.code === RPC_ERROR_CODES.METHOD_NOT_FOUND) {
      absent.add(method);
      return null;
    }
    throw error;
  }
}

/** For tests: forget what engines said they lack. */
export const forgetAbsent = () => absent.clear();

/** `make.kinds` when served; null otherwise (the table stands). A failed read is null too. */
export function useServedKinds(read: MakeReads["makeKinds"]): readonly ServedKind[] | null {
  const kinds = useQuery({
    queryKey: ["make-kinds"],
    enabled: !!read,
    retry: false,
    queryFn: () => (read ? readServed("make.kinds", read) : Promise.resolve(null)),
  });
  return kinds.data ?? null;
}

/** `brand.get` when served; null otherwise (the Teach row stands). */
export function useBrandKit(read: MakeReads["brand"]): BrandKit | null {
  const kit = useQuery({
    queryKey: ["brand-kit"],
    enabled: !!read,
    retry: false,
    queryFn: () => (read ? readServed("brand.get", read) : Promise.resolve(null)),
  });
  return kit.data ?? null;
}
