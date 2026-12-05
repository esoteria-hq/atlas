// Browser controls at the top of a chat that used a browser. The Cloud computer entry (Atlas's own
// browsing, a helper it handed browsing to, or Atlas asking the user for a step there): the
// computer's stage (Sleeping, Waking up…, Awake; what that leaves out, such as why it can't be
// used, in its description and tooltip), lit while the engine says a step on the cloud computer
// runs (its `on_cloud_computer` beside the Status line, whatever words Atlas set there) and for
// 2.5 s after, and a click opens or hides the Screen in the side pane, its live view
// watched until Take control. It is lit too while a computerUse helper runs, whatever its status
// words. It sits at the chat's top and opens the side pane's Screen, and it alone says the stage
// beside the chat. It is drawn from what the chat's stored replies and helper jobs
// say of the computer (`cloudComputerUse`), and from its lighting once lit, so it shows from a
// chat's first message, stays after the work ends and comes back after a reload. Opening the Screen only watches: it never wakes the computer or takes it from Atlas
// (`docs/adr/2026-11-10-the-cloud-computers-state-is-the-engines.md`).
import { useStore } from "@nanostores/react";
import { useEffect, useId, useState } from "react";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { after } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { type ScreenState, useScreenStore } from "../../store/screen";
import { SCREEN_ITEM, useSidePane } from "../../store/side-pane";
import { stageDetail, stageWords, waitsForRep } from "../screen";
import { useChatStores } from "./chat-context";

/** How long the entry stays lit after Atlas leaves the computer. */
const LIT_AFTER_MS = 2_500;

const BUSY = "Atlas is using its cloud computer right now";

/** The entry for chat `sessionId`; keyed by the chat, so its hold never carries to another. */
export function CloudComputerEntry({
  sessionId,
  now,
  used: usedInChat,
}: {
  sessionId: string | null;
  /** Atlas, or a helper of its, is on the computer now (`cloudComputerUse`). */
  now: boolean;
  /** The chat's replies or helpers used the computer (`cloudComputerUse`). */
  used: boolean;
}) {
  const screen = useStore(useScreenStore().$screen);
  const pane = useSidePane();
  const open = pane.of(useStore(pane.$pane), sessionId).showing?.kind === "screen";
  const stageId = useId();
  const whyId = useId();
  const busyId = useId();
  const lit = useLitFor(now, LIT_AFTER_MS);
  const [litHere, setLitHere] = useState(lit);
  if (lit && !litHere) setLitHere(true);
  const used = litHere || (screen.available && screen.paneSessionId === sessionId) || usedInChat;
  if (!used) return null;
  if (screen.browser === "atlas_chrome") {
    return sessionId && screen.paneSessionId === sessionId ? (
      <BrowserWindow state={screen} />
    ) : null;
  }
  const stage = stageWords(screen.lifecycle);
  const why = stageDetail(screen);
  // Only the ids of what is drawn: the stage, what it leaves out, Atlas on it now.
  const described = [stage && stageId, why && whyId, lit && busyId].filter(Boolean).join(" ");
  return (
    <button
      type="button"
      // A face that opens what it shows, the cloud computer.
      data-raw="tile"
      aria-label="Cloud computer"
      aria-describedby={described || undefined}
      aria-expanded={open}
      title={lit ? BUSY : (why ?? (open ? "Hide the Screen" : "Show the Screen"))}
      data-lit={lit || undefined}
      className={cn(
        "flex flex-none items-center gap-2 rounded-[8px] px-2 py-1 text-meta outline-none hover:bg-paper-3 focus-visible:ring-2 focus-visible:ring-grow-line",
        lit ? "text-ink" : "text-ink-3",
        open && "bg-paper-2",
      )}
      onClick={() => (open ? pane.close(sessionId) : pane.open(sessionId, SCREEN_ITEM))}
    >
      <Icon name="computer" size="s" />
      <span className="font-medium">Cloud computer</span>
      {stage && (
        <span id={stageId} className="text-ink-3">
          {stage}
        </span>
      )}
      {why && (
        <span id={whyId} className="sr-only">
          {why}
        </span>
      )}
      {lit && (
        <>
          <span id={busyId} className="sr-only">
            {BUSY}
          </span>
          <span
            aria-hidden="true"
            className="size-[6px] rounded-full bg-work animate-pulse motion-reduce:animate-none"
          />
        </>
      )}
    </button>
  );
}

function BrowserWindow({ state }: { state: ScreenState }) {
  const screen = useScreenStore();
  const { chat } = useChatStores();
  const held = state.holder === "user";
  const press = () => {
    if (held) return void screen.handBack();
    const newest = chat.$chat.get().messages.at(-1);
    void screen.takeOver(waitsForRep(state, newest?.role === "atlas" ? newest : null));
  };
  return (
    <div className="flex flex-none flex-col items-end gap-1">
      <Button variant="soft" size="sm" onClick={press}>
        {held ? "Hand back" : "Open browser window"}
      </Button>
      {state.problem && (
        <p role="status" className="m-0 max-w-48 text-right text-faint text-ink-3">
          {state.problem}
        </p>
      )}
    </div>
  );
}

/** `on`, staying true for `ms` after it turns false. */
function useLitFor(on: boolean, ms: number): boolean {
  const [held, setHeld] = useState(on);
  if (on && !held) setHeld(true);
  useEffect(() => (on || !held ? undefined : after(ms, () => setHeld(false))), [on, held, ms]);
  return on || held;
}
