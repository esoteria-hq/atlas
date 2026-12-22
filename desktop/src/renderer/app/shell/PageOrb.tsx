// The orb: Atlas on every page, in one place and one size, the top bar's right end. It tells what
// Atlas is doing anywhere in the app: at rest, at work in any chat, or stopped on the user. No page
// draws an orb of its own, so there is only ever this one; a press opens Search or ask.
import { useStore } from "@nanostores/react";
import { createContext, use } from "react";
import { needCounts, useNeeds } from "../../api/needs";
import { Orb } from "../../components/orb/Orb";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { useChatStores } from "../session/chat-context";
import { atWork, IDLE, turnOf } from "../../store/turns";

/** Opens Search or ask, which the shell holds. */
export const OpenSearch = createContext<() => void>(() => undefined);

const SAID = {
  working: "Atlas, at work",
  alerting: "Atlas, stopped until you answer",
  idle: "Atlas, ready",
} as const;

export function PageOrb({ className }: { className?: string }) {
  const openSearch = use(OpenSearch);
  const turns = useStore(useChatStores().chat.$turns);
  const { items } = useNeeds();
  const working = [...turns.values()].some((chat) => atWork(turnOf(chat, IDLE)));
  const state = working ? "working" : needCounts(items).stops > 0 ? "alerting" : "idle";
  return (
    <Button
      variant="ghost"
      size="icon"
      data-page-orb={state}
      aria-label={SAID[state]}
      title={SAID[state]}
      onClick={openSearch}
      className={cn("flex-none", className)}
    >
      <Orb size={30} state={state} />
    </Button>
  );
}
