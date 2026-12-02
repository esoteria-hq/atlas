// First-discovery RPC behavior used by the whole-window renderer harness and browser preview.
import type { DiscoveryStatus } from "../../src/contract/generated";
import type { Handler } from "./fake-approval-cards-engine";

export const NO_DISCOVERY: DiscoveryStatus = {
  state: "excluded",
  started_at: null,
  window_after: null,
  first_card_at: null,
  target_at: null,
  findings: [],
  accounts: [],
};

export function discoveryHandlers(
  current: () => DiscoveryStatus,
  seen: string[],
): {
  "discovery.status": Handler<"discovery.status">;
  "discovery.seen": Handler<"discovery.seen">;
} {
  return {
    "discovery.status": (_params, { answer }) => answer(structuredClone(current())),
    "discovery.seen": ({ task_id }, { answer }) => {
      const finding = current().findings?.find((f) => f.task_id === task_id);
      if (finding && !finding.seen_at) {
        finding.seen_at = Date.now() / 1000;
        seen.push(task_id);
      }
      answer({ recorded: !!finding });
    },
  };
}
