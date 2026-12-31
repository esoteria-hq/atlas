// Needs you's lifecycle tabs (All, Set aside, Done), and the key that sends the everyday drafts
// together, from a window that lists them (`SendDrafts`).
import { useStore } from "@nanostores/react";
import { Tabs } from "../../components/page";
import { useState } from "react";
import { MOST_IN_A_PRESS } from "../../api/card-groups";
import type { ApprovalCard } from "../../../contract/generated";
import type { Need } from "../../api/needs";
import { Button } from "../../components/ui/button";
import { useApprovals } from "../../store/approvals";
import { draftSubmission } from "../../store/card-drafts";
import { $heard } from "../../store/voice";
import type { CardPart } from "../../store/chat";
import { sendTogether } from "./flown";
import { SendDrafts } from "./SendDrafts";

/** What one press would send, by what each is: "2 emails and 1 Slack message". */
export function draftWords(drafts: readonly Pick<ApprovalCard, "kind">[]): string {
  const emails = drafts.filter((card) => card.kind === "email.send").length;
  const posts = drafts.length - emails;
  return [
    emails > 0 && `${emails} ${emails === 1 ? "email" : "emails"}`,
    posts > 0 && `${posts} Slack ${posts === 1 ? "message" : "messages"}`,
  ]
    .filter(Boolean)
    .join(" and ");
}

export type NeedsTab = "all" | "aside" | "done";

const SAFE_BATCH_KINDS = new Set(["email.send", "slack.send"]);

/** The everyday drafts one press may send together, each decided on its own: none that only a click
 * on its own card approves, or that the user has begun to change. */
function safeDraftParts(items: readonly Need[]): CardPart[] {
  return items.flatMap((need) => {
    if (need.from !== "approval" || need.kind !== "yes" || need.heldBy || need.leaving) return [];
    const parts = need.group ?? [need.part];
    return parts.filter((part) => {
      const card = part.card;
      return (
        card.status === "pending" &&
        !part.deciding &&
        SAFE_BATCH_KINDS.has(card.kind) &&
        !card.click_only &&
        !card.review_problem &&
        !card.paused_by_rule &&
        !draftSubmission({ id: card.id, revision: card.content_revision ?? 1 }).snapshot
      );
    });
  });
}

export function NeedsToolbar({
  items,
  all,
  tab,
  setAsideCount,
  doneCount,
  onTab,
}: {
  items: readonly Need[];
  /** How many wait on the user, what was flicked away and can come back included. */
  all: number;
  tab: NeedsTab;
  setAsideCount: number;
  doneCount: number;
  onTab: (next: NeedsTab) => void;
}) {
  const approvals = useApprovals();
  const showTabs = setAsideCount > 0 || doneCount > 0 || tab !== "all";
  // One already on its way, counting down on its own, is no part of the next press.
  const heard = useStore($heard);
  const drafts = safeDraftParts(items)
    .filter((part) => !heard[part.card.id])
    .slice(0, MOST_IN_A_PRESS);
  // Those its window was opened for: one that comes in meanwhile is never sent unseen.
  const [asked, setAsked] = useState<ReadonlySet<string> | null>(null);
  const listed = asked ? drafts.filter((part) => asked.has(part.card.id)) : [];
  const send = (cards: readonly ApprovalCard[]) => {
    setAsked(null);
    sendTogether(cards, `Sending ${draftWords(cards)}.`, approvals.decided);
  };

  const tabs: readonly { key: NeedsTab; label: string; count: number; show: boolean }[] = [
    { key: "all", label: "All", count: all, show: true },
    {
      key: "aside",
      label: "Set aside",
      count: setAsideCount,
      show: setAsideCount > 0 || tab === "aside",
    },
    { key: "done", label: "Done", count: doneCount, show: doneCount > 0 || tab === "done" },
  ];

  return (
    <div className="flex min-h-9 flex-wrap items-center gap-2">
      {showTabs && (
        <div className="flex">
          <Tabs
            tabs={tabs.filter((entry) => entry.show)}
            current={tab}
            onPick={onTab}
            label="Filter Needs you"
          />
        </div>
      )}
      {tab === "all" && drafts.length > 1 && (
        <Button
          variant="quiet"
          className="-my-2 ml-auto"
          onClick={() => setAsked(new Set(drafts.map((part) => part.card.id)))}
        >
          Send {draftWords(drafts.map((part) => part.card))}
        </Button>
      )}
      {listed.length > 0 && (
        <SendDrafts
          title="Send together"
          drafts={listed}
          onSend={send}
          onClose={() => setAsked(null)}
        />
      )}
    </div>
  );
}
