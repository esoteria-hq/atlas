import { type QueryClient } from "@tanstack/react-query";
import { type namespace } from "../cache";

export function sessionMissing(_error: unknown) {
  return false;
}

export function forgetChat(
  _queries: QueryClient,
  _cache: ReturnType<typeof namespace>,
  _id: string,
) {}
