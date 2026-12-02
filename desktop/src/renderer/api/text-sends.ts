// How texts from the user's Mac go, as Settings › Auto-review › Texts shows them
// (`text_sends.read`): Text anyone without asking (`text_sends.without_asking`), and the allowed
// recipients, each with Remove (`text_sends.remove_recipient`); each change answers how texts go
// now. Always allow pressed on a text card in a chat adds a person once the text went: the list is
// read again then, so an open Settings shows them at once.
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import type { EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";
import { kept } from "./page-copy";

export const TEXT_SENDS_KEY = ["text-sends"] as const;

const textSendsQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: TEXT_SENDS_KEY,
    queryFn: () => engine.request("text_sends.read", {}),
    ...kept,
  });

export function useTextSends() {
  const engine = useEngine();
  const queries = useQueryClient();
  useEffect(
    () =>
      engine.on("approval.update", ({ payload: { card } }) => {
        if (card.allowed_recipient_outcome === "added")
          void queries.invalidateQueries({ queryKey: TEXT_SENDS_KEY });
      }),
    [engine, queries],
  );
  return useQuery(textSendsQuery(engine));
}

/** Turns Text anyone without asking on or off and keeps how texts go as the engine answers; throws
 * when it wasn't saved. */
export function useSendTextsWithoutAsking() {
  const engine = useEngine();
  const queries = useQueryClient();
  return async (on: boolean) => {
    queries.setQueryData(TEXT_SENDS_KEY, await engine.once("text_sends.without_asking", { on }));
  };
}

/** Removes one allowed recipient and keeps how texts go as the engine answers; throws when they
 * weren't removed. */
export function useRemoveAllowedRecipient() {
  const engine = useEngine();
  const queries = useQueryClient();
  return async (handle: string) => {
    const left = await engine.once("text_sends.remove_recipient", { handle });
    queries.setQueryData(TEXT_SENDS_KEY, left);
  };
}
