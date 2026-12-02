// The pages read again when the engine says what they rest on changed, whoever changed it
// (routines.changed, connections.changed, a card's approval.update, financial.changed), so an open
// page follows the engine live rather than until a reload, as Grok Bot's devices all follow the
// same rows (~/code/grok-re/system-prompt/cards/CARD-STATES-AND-RELIABILITY.md:58).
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

/** The reads resting on the user's connections: the Connectors page, its custom connections (whose
 * lost ones the account menu counts too), the calendar's months and the mailbox. */
const ON_CONNECTIONS: readonly QueryKey[] = [
  CONNECTORS_KEY,
  MCP_KEY,
  WAYS_IN_KEY,
  ["meetings"],
  MAIL_ACCOUNT_KEY,
];

/** The reads resting on what the cards are worth: Home's In play line and the month's tally. */
const ON_CARDS_MONEY: readonly QueryKey[] = [FINANCIAL_KEY, TALLY_KEY];

/** Reads the routines again on routines.changed, what rests on the connections on
 * connections.changed, and the money on a card's change or financial.changed (a page the engine
 * follows aside, which it names itself when its money changes): held reads too, so
 * a page opened later never first shows the state from before (a calendar month read before
 * Google was connected said "No calendar is connected"; live 2026-11-07 Home's In play kept the
 * old Grow total after "it's worth 30k" on Needs you). A burst of events while a read goes
 * reads once more after it lands (`readAgainOneAtATime`). Returns the stop. */
export function readPagesAgainOnChange(engine: EngineClient, queries: QueryClient): () => void {
  const readAgain = (keys: readonly QueryKey[], predicate?: (query: Query) => boolean) => {
    const reads = keys.map((queryKey) =>
      readAgainOneAtATime(queries, { queryKey, predicate, refetchType: "all" }),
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
    engine.on("approval.update", readAgain(ON_CARDS_MONEY)),
    engine.onProfileEvent("financial.changed", readAgain(ON_CARDS_MONEY, unfollowed)),
  ];
  return () => {
    for (const stop of stops) stop();
  };
}
