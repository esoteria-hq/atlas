// The chat's Cloud computer entry, at the top of a chat that used the cloud computer (Atlas's own
// browsing, a helper it handed browsing to, or Atlas asking the user for a step there): the
// computer's stage (Sleeping, Waking up…, Awake; what that leaves out, such as why it can't be
// used, in its description and tooltip), lit while the engine says a step on the cloud computer
// runs (its `on_cloud_computer` beside the Status line, whatever words Atlas set there) and for
// 2.5 s after, and a click opens or hides the Screen in the side pane. It is Grok Bot's info-pane
// "Bot's computer" card (`yGkA3X`, `paneKey: "bot-computer"`, its status app@1717932) with its
// header's lit name ("Bot is using computer right now", `Ss5wA0`, app@3224014, lit from
// `isComputerUseActive`: the agent has a running computerUse helper, app@2914148 and app@2914728,
// not its status words; held 2.5 s by `computer-active-hold`, app@2900982), all in
// `~/code/grok-re/static/v0793/extracted/dist/renderer/assets/index.eager-app-Bpx4jnxc.js`;
// clicking it opens the computer's live view, watching until Take control
// (`~/code/atlas-studies/grokbot/changelog/grok-bot-changelog-2026-10-27.md:251`). Atlas has no
// info pane, so the entry sits at the chat's top and opens the side pane's Screen, and it alone
// says the stage beside the chat. It is drawn from what the chat's stored replies and helper jobs
// say of the computer (`cloudComputerUse`), and from its lighting once lit, so it shows from a
// chat's first message, stays after the work ends and comes back after a reload. Opening the Screen only watches: it never wakes the computer or takes it from Atlas
// (`docs/adr/2026-11-10-the-cloud-computers-state-is-the-engines.md`).
import { useStore } from "@nanostores/react";
import { useEffect, useId, useState } from "react";
import { Icon } from "../../components/icon";
import { after } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { useScreenStore } from "../../store/screen";
import { SCREEN_ITEM, useSidePane } from "../../store/side-pane";
import { stageDetail, stageWords } from "../screen";

/** How long the entry stays lit after Atlas leaves the computer: Grok Bot's hold. */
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
  const stage = stageWords(screen.lifecycle);
  const why = stageDetail(screen);
  // Only the ids of what is drawn: the stage, what it leaves out, Atlas on it now.
  const described = [stage && stageId, why && whyId, lit && busyId].filter(Boolean).join(" ");
  return (
    <button
      type="button"
      // A face that opens what it shows, the cloud computer, as Grok Bot's computer card does.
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

/** `on`, staying true for `ms` after it turns false. */
function useLitFor(on: boolean, ms: number): boolean {
  const [held, setHeld] = useState(on);
  if (on && !held) setHeld(true);
  useEffect(() => (on || !held ? undefined : after(ms, () => setHeld(false))), [on, held, ms]);
  return on || held;
}
