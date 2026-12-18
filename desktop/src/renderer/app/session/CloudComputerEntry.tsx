// The chat's entry for where Atlas browses: the cloud computer's stage, lit while Atlas works
// there; opens the Screen.
// The Screen only watches (docs/adr/2026-11-10-the-cloud-computers-state-is-the-engines.md).
import { useStore } from "@nanostores/react";
import { useEffect, useId, useState } from "react";
import { Icon } from "../../components/icon";
import { after } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { useScreenStore } from "../../store/screen";
import { SCREEN_ITEM, useSidePane } from "../../store/side-pane";
import {
  BrowserStatusDot,
  browserStatus,
  isCloudComputer,
  placeWords,
  stageDetail,
  stageWords,
} from "../screen";

/** How long the entry stays lit after Atlas leaves the computer. */
export const LIT_AFTER_MS = 2_500;

export function CloudComputerEntry({
  sessionId,
  now,
  used: usedInChat,
}: {
  sessionId: string | null;
  now: boolean;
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
  if (!used || screen.browser === null || screen.browser === "none") return null;
  const staged = isCloudComputer(screen);
  const name = placeWords(screen.browser).name;
  const busy = `Atlas is using ${staged ? "its cloud computer" : "its browser"} right now`;
  const stage = staged ? stageWords(screen.lifecycle) : null;
  const status = browserStatus(screen, now || (lit && screen.chromeStatus !== "closed"));
  const why = stageDetail(screen);
  const described = [stage && stageId, status && stageId, why && whyId, lit && busyId]
    .filter(Boolean)
    .join(" ");
  const compact = status !== null && open;
  return (
    <button
      type="button"
      data-raw="tile"
      aria-label={name}
      aria-describedby={described || undefined}
      aria-expanded={open}
      title={lit ? busy : (why ?? (open ? `Hide ${name}` : `Show ${name}`))}
      data-lit={lit || undefined}
      className={cn(
        "flex flex-none items-center rounded-[8px] py-1 text-meta outline-none hover:bg-paper-3 focus-visible:ring-2 focus-visible:ring-grow-line",
        compact ? "gap-1.5 px-2" : "gap-2 px-2",
        lit || status?.kind === "yours" ? "text-ink" : "text-ink-3",
        open && "bg-paper-2",
      )}
      onClick={() => (open ? pane.close(sessionId) : pane.open(sessionId, SCREEN_ITEM))}
    >
      <Icon name="computer" size="s" />
      {status ? (
        compact ? (
          <>
            <BrowserStatusDot kind={status.kind} />
            <span id={stageId} className="sr-only">
              {status.label}
            </span>
          </>
        ) : (
          <>
            <span className="font-medium">Browser</span>
            <span id={stageId} className="text-ink-3">
              {status.label}
            </span>
            <BrowserStatusDot kind={status.kind} />
          </>
        )
      ) : (
        <>
          <span className="font-medium">{name}</span>
          {stage && (
            <span id={stageId} className="text-ink-3">
              {stage}
            </span>
          )}
          {lit && (
            <span
              aria-hidden="true"
              className="size-[6px] rounded-full bg-work animate-pulse motion-reduce:animate-none"
            />
          )}
        </>
      )}
      {why && (
        <span id={whyId} className="sr-only">
          {why}
        </span>
      )}
      {lit && (
        <span id={busyId} className="sr-only">
          {busy}
        </span>
      )}
    </button>
  );
}

function useLitFor(on: boolean, ms: number): boolean {
  const [held, setHeld] = useState(on);
  if (on && !held) setHeld(true);
  useEffect(() => (on || !held ? undefined : after(ms, () => setHeld(false))), [on, held, ms]);
  return on || held;
}
