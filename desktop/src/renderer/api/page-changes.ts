// The pages read again when the engine says what they rest on changed, so an open page follows it
// live.
import { useEffect } from "react";
import type { Query, QueryClient, QueryKey } from "@tanstack/react-query";
import type { EngineClient } from "../../shared/engine-client";
import { CONNECTORS_KEY, WAYS_IN_KEY } from "./connectors";
import { MCP_KEY } from "./custom-mcp";
import { FINANCIAL_KEY } from "./financial";
import { unfollowed } from "./followed-pages";
import { MAIL_ACCOUNT_KEY } from "./mail";
import { readAgainOneAtATime } from "./read-again";
import { ROUTINES_KEY } from "./routines";
import { TALLY_KEY } from "./worth";

const ON_CONNECTIONS: readonly QueryKey[] = [
  CONNECTORS_KEY,
  MCP_KEY,
  WAYS_IN_KEY,
  ["meetings"],
  MAIL_ACCOUNT_KEY,
];

const ON_CARDS_MONEY: readonly QueryKey[] = [FINANCIAL_KEY, TALLY_KEY];

/** Reads the routines again on routines.changed, what rests on the connections on
 * connections.changed, and the money on a card's change or financial.changed, held reads too, one
 * read at a time. Returns the stop. */
export function readPagesAgainOnChange(engine: EngineClient, queries: QueryClient): () => void {
  const readAgain = (keys: readonly QueryKey[], predicate?: (query: Query) => boolean) => {
    const reads = keys.map((queryKey) =>
      readAgainOneAtATime(queries, {
        queryKey,
        ...(predicate ? { predicate } : {}),
        refetchType: "active",
      }),
    );
    return () => {
      for (const read of reads) read();
    };
  };
  const stops = [
    engine.onProfileEvent(
      "routines.changed",
      readAgainOneAtATime(queries, { queryKey: ROUTINES_KEY }),
    ),
    engine.onProfileEvent("connections.changed", readAgain(ON_CONNECTIONS)),
    engine.on("approval.update", readAgain(ON_CARDS_MONEY, unfollowed)),
    engine.onProfileEvent("financial.changed", readAgain(ON_CARDS_MONEY, unfollowed)),
  ];
  return () => {
    for (const stop of stops) stop();
  };
}

/** Re-reads routines, connections, and financial views when `engine` announces changes. */
export function useReadPagesOnChange(engine: EngineClient, queries: QueryClient): void {
  useEffect(() => readPagesAgainOnChange(engine, queries), [engine, queries]);
}
