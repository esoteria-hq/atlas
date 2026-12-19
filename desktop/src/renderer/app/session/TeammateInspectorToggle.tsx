// Quiet single panel toggle in a Teammate header that opens or closes the Option 1 SidePane.
import { useStore } from "@nanostores/react";
import { Icon } from "../../components/icon";
import { cn } from "../../lib/utils";
import { SCREEN_ITEM, TEAMMATE_DETAILS_ITEM, useSidePane } from "../../store/side-pane";
import { BrowserStatusDot } from "../screen";

export function TeammateInspectorToggle({
  sessionId,
  browsingNow,
}: {
  sessionId: string | null;
  browsingNow: boolean;
}) {
  const sidePane = useSidePane();
  const pane = useStore(sidePane.$pane);
  const here = sidePane.of(pane, sessionId);
  const paneShowing = here.showing !== null;

  const toggle = () => {
    if (paneShowing) {
      sidePane.close(sessionId);
      return;
    }
    if (browsingNow) {
      sidePane.open(sessionId, SCREEN_ITEM);
      return;
    }
    const last = here.lastShowing ?? here.opened.at(-1);
    if (last) {
      sidePane.open(sessionId, last);
      return;
    }
    sidePane.open(sessionId, TEAMMATE_DETAILS_ITEM);
  };

  return (
    <button
      type="button"
      data-raw="tile"
      data-teammate-inspector-toggle=""
      aria-label="Toggle teammate details"
      aria-expanded={paneShowing}
      title={paneShowing ? "Hide panel" : "Show teammate details, files, and browser"}
      onClick={toggle}
      className={cn(
        "inline-flex flex-none items-center gap-1.5 rounded-[6px] px-2 py-1 text-meta transition-colors outline-none hover:bg-paper-3 hover:text-ink focus-visible:ring-2 focus-visible:ring-grow-line",
        paneShowing || browsingNow ? "text-ink" : "text-ink-3",
        paneShowing && "bg-paper-2",
      )}
    >
      <Icon name="panel" size="s" />
      <span>Details</span>
      {browsingNow && <BrowserStatusDot kind="browsing" />}
    </button>
  );
}
