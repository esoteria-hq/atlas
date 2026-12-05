// What Make reads from an engine newer than this window knows: `make.kinds` and `brand.get`.
import { useQuery } from "@tanstack/react-query";
import { RPC_ERROR_CODES } from "../../../contract/generated";
import { EngineError } from "../../../shared/engine-client";
import type { ServedKind } from "./kinds";
import type { BrandKit } from "./YourLook";

export interface MakeReads {
  makeKinds: (() => Promise<readonly ServedKind[]>) | null;
  brand: (() => Promise<BrandKit | null>) | null;
}

export const MAKE_READS: MakeReads = { makeKinds: null, brand: null };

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

export const forgetAbsent = () => absent.clear();

export function useServedKinds(read: MakeReads["makeKinds"]): readonly ServedKind[] | null {
  const kinds = useQuery({
    queryKey: ["make-kinds"],
    enabled: !!read,
    retry: false,
    queryFn: () => (read ? readServed("make.kinds", read) : Promise.resolve(null)),
  });
  return kinds.data ?? null;
}

export function useBrandKit(read: MakeReads["brand"]): BrandKit | null {
  const kit = useQuery({
    queryKey: ["brand-kit"],
    enabled: !!read,
    retry: false,
    queryFn: () => (read ? readServed("brand.get", read) : Promise.resolve(null)),
  });
  return kit.data ?? null;
}
