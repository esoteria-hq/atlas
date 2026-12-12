import type { QueryClient } from "@tanstack/react-query";
import type { ChangedPage } from "../../../desktop/src/contract/generated";

const dependent: Partial<Record<ChangedPage, string[]>> = {
  connections: ["calendar", "routines", "safety"],
  browser: ["connections", "safety"],
  model: ["safety"],
  upcoming: ["calendar", "routines"],
  cards: ["approvals", "money", "chats"],
  approvals: ["decision", "review"],
  chats: ["tasks"],
  calendar: ["meeting-history"],
};

/** Wait for any older read to land before requesting changed data. Coalesce bursts while
 * preserving another pass for changes that arrive during that request. */
export function pageUpdates(queries: QueryClient) {
  const pending = new Set<string>();
  const active = new Set<string>();
  let closed = false;
  const read = async (key: string) => {
    active.add(key);
    const queryKey = [key];
    try {
      while (!closed && pending.has(key)) {
        await queries.refetchQueries(
          { queryKey, fetchStatus: "fetching", type: "active" },
          { cancelRefetch: false },
        );
        if (closed) return;
        pending.delete(key);
        await queries.invalidateQueries({ queryKey }, { cancelRefetch: false });
      }
    } finally {
      active.delete(key);
    }
  };
  return {
    changed(pages: readonly ChangedPage[]) {
      if (closed) return;
      for (const page of pages) {
        for (const key of [page, ...(dependent[page] ?? [])]) {
          pending.add(key);
          if (!active.has(key)) void read(key);
        }
      }
    },
    close() {
      closed = true;
      pending.clear();
    },
  };
}
